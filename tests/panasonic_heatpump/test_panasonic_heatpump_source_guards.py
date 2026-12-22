"""
Source-level regression tests for the panasonic_heatpump C++ component.

The ``set_command_*`` setters read from ``heatpump_default_message_``, which is
empty until the first response frame has been received. These tests make sure
every setter checks the vector before accessing it, so the guards cannot be
dropped accidentally.
"""

import os
import re

import pytest

COMPONENT_PATH = os.path.join(
    os.path.dirname(__file__), "..", "..", "components", "panasonic_heatpump"
)
HEADER_PATH = os.path.join(COMPONENT_PATH, "panasonic_heatpump.h")
CPP_PATH = os.path.join(COMPONENT_PATH, "panasonic_heatpump.cpp")
COMMANDS_HEADER_PATH = os.path.join(COMPONENT_PATH, "commands.h")
COMMANDS_CPP_PATH = os.path.join(COMPONENT_PATH, "commands.cpp")
SENSOR_HEADER_PATH = os.path.join(
    COMPONENT_PATH, "sensor", "panasonic_heatpump_sensor.h"
)
SENSOR_CPP_PATH = os.path.join(
    COMPONENT_PATH, "sensor", "panasonic_heatpump_sensor.cpp"
)
TEXT_SENSOR_CPP_PATH = os.path.join(
    COMPONENT_PATH, "text_sensor", "panasonic_heatpump_text_sensor.cpp"
)
BINARY_SENSOR_HEADER_PATH = os.path.join(
    COMPONENT_PATH, "binary_sensor", "panasonic_heatpump_binary_sensor.h"
)
BINARY_SENSOR_CPP_PATH = os.path.join(
    COMPONENT_PATH, "binary_sensor", "panasonic_heatpump_binary_sensor.cpp"
)
BINARY_SENSOR_INIT_PATH = os.path.join(COMPONENT_PATH, "binary_sensor", "__init__.py")
TEXT_SENSOR_HEADER_PATH = os.path.join(
    COMPONENT_PATH, "text_sensor", "panasonic_heatpump_text_sensor.h"
)
TEXT_SENSOR_INIT_PATH = os.path.join(COMPONENT_PATH, "text_sensor", "__init__.py")
DECODE_CPP_PATH = os.path.join(COMPONENT_PATH, "decode.cpp")
SELECT_CPP_PATH = os.path.join(
    COMPONENT_PATH, "select", "panasonic_heatpump_select.cpp"
)

SETTERS = [
    "set_command_high_nibble",
    "set_command_low_nibble",
    "set_command_byte",
    "set_command_curve",
]

GUARD_PATTERN = re.compile(
    r"this->heatpump_default_message_\.empty\(\)\s*\|\|\s*"
    r"this->heatpump_default_message_\.size\(\)\s*<=\s*index"
)


def _read_source():
    with open(CPP_PATH, encoding="utf-8") as cpp_file:
        return cpp_file.read()


def _function_body(source, setter):
    """Return the body of ``PanasonicHeatpumpComponent::<setter>``."""
    signature = f"void PanasonicHeatpumpComponent::{setter}("
    start = source.index(signature)
    return _body_after(source, start)


def _body_after(source, start):
    """Return the brace-delimited body that starts at or after ``start``."""
    body_start = source.index("{", start)

    depth = 0
    for index in range(body_start, len(source)):
        if source[index] == "{":
            depth += 1
        elif source[index] == "}":
            depth -= 1
            if depth == 0:
                body_end = index + 1
                return source[body_start:body_end]

    raise AssertionError(f"Unterminated function body at offset {start}")


@pytest.mark.parametrize("setter", SETTERS)
def test_setter_guards_default_message(setter):
    """Each setter must reject missing/too short default messages."""
    body = _function_body(_read_source(), setter)

    guard = GUARD_PATTERN.search(body)
    assert guard is not None, f"{setter} is missing the heatpump_default_message_ guard"
    guard_end = guard.end()
    assert "return;" in body[guard_end:], f"{setter} guard does not return early"

    first_access = body.find("heatpump_default_message_[")
    assert (
        first_access == -1 or guard.start() < first_access
    ), f"{setter} accesses heatpump_default_message_ before the guard"


def test_curve_reads_fixed_indices_only_after_guard():
    """set_command_curve reads fixed curve indices and must be guarded first."""
    body = _function_body(_read_source(), "set_command_curve")

    guard = GUARD_PATTERN.search(body)
    assert guard is not None

    for index in (75, 78, 86, 93):
        access = body.find(f"heatpump_default_message_[{index}]")
        assert access == -1 or guard.start() < access


SENSOR_ID_PATTERN = re.compile(r"CONF_(?:TOP|XTOP)\d+")


def _read_file(path):
    with open(path, encoding="utf-8") as file:
        return file.read()


def test_sensor_unsupported_detection_covers_every_sensor():
    """Every sensor ID must have an out-of-range mapping for unsupported fields."""
    header = _read_file(SENSOR_HEADER_PATH)
    enum_body = _body_after(header, header.index("enum SensorIds"))
    declared = set(SENSOR_ID_PATTERN.findall(enum_body))

    cpp = _read_file(SENSOR_CPP_PATH)
    body = _body_after(cpp, cpp.index("bool PanasonicHeatpumpSensor::is_unsupported_"))
    handled = set(SENSOR_ID_PATTERN.findall(body))

    assert declared == handled


def test_optional_water_sensors_detect_minus_78():
    """Optional zone/buffer/solar/pool sensors report 0x32 (-78 °C) when absent."""
    cpp = _read_file(SENSOR_CPP_PATH)
    body = _body_after(cpp, cpp.index("bool PanasonicHeatpumpSensor::is_unsupported_"))

    start = body.index("case SensorIds::CONF_TOP36:")
    end = body.index("return is_near(value, -128.0f) || is_near(value, -78.0f);", start)
    group = body[start:end]

    for sensor_id in (
        "CONF_TOP36",
        "CONF_TOP37",
        "CONF_TOP46",
        "CONF_TOP47",
        "CONF_TOP48",
    ):
        assert f"SensorIds::{sensor_id}" in group


def test_sensor_publish_uses_unsupported_detection():
    """Sensors must publish an unknown state for unsupported fields."""
    cpp = _read_file(SENSOR_CPP_PATH)
    body = _body_after(
        cpp, cpp.index("void PanasonicHeatpumpSensor::publish_new_state(")
    )

    assert "!this->parent_->get_report_unsupported_values()" in body
    assert "is_unsupported_(new_state)" in body
    assert "publish_state(NAN)" in body


def test_text_sensor_maps_undefined_to_unknown():
    """Text sensors must always publish ``unknown`` instead of ``UNDEFINED``."""
    cpp = _read_file(TEXT_SENSOR_CPP_PATH)
    body = _body_after(
        cpp, cpp.index("void PanasonicHeatpumpTextSensor::publish_new_state(")
    )

    assert "get_report_unsupported_values()" not in body
    assert 'new_state == "UNDEFINED"' in body
    assert 'publish_state("unknown")' in body


def test_select_skips_undefined_option():
    """Selects must not publish UNDEFINED as an option."""
    cpp = _read_file(SELECT_CPP_PATH)
    body = _body_after(
        cpp, cpp.index("void PanasonicHeatpumpSelect::publish_new_state(")
    )

    assert 'new_state == "UNDEFINED"' in body
    assert "publish_state(new_state)" in body


def test_optional_pcb_buffer_and_send_interval():
    """Optional PCB emulation defines a 19-byte buffer and 1000 ms send interval."""
    commands_header = _read_file(COMMANDS_HEADER_PATH)
    assert "#define OPTIONAL_MESSAGE_SIZE 20" in commands_header

    header = _read_file(HEADER_PATH)
    assert "DEFAULT_OPTIONAL_PCB_SEND_INTERVAL{1000}" in header
    assert "optional_pcb_send_interval_{DEFAULT_OPTIONAL_PCB_SEND_INTERVAL}" in header
    assert "std::array<uint8_t, OPTIONAL_MESSAGE_SIZE - 1> optional_pcb_data_" in header
    assert "void set_demand_control(uint8_t percent);" in header
    assert "void set_demand_control_step(uint8_t step);" in header
    assert "void set_sg_ready_mode(uint8_t mode);" in header
    assert "void set_buffer_temp(float temp);" in header
    assert "void set_z1_room_temp(float temp);" in header
    assert "void set_z1_water_temp(float temp);" in header
    assert "void set_pool_temp(float temp);" in header
    assert "void set_z2_room_temp(float temp);" in header
    assert "void set_z2_water_temp(float temp);" in header
    assert "void set_solar_temp(float temp);" in header
    assert "void set_heat_cool_mode(uint8_t mode);" in header
    assert "void set_compressor_state(uint8_t state);" in header
    assert "void set_external_thermostat_1(uint8_t state);" in header
    assert "void set_external_thermostat_2(uint8_t state);" in header


def test_optional_pcb_setters_validate_and_send():
    """Optional PCB setters must validate ranges, auto-enable, and queue a frame."""
    source = _read_source()

    demand_body = _function_body(source, "set_demand_control")
    assert "percent < 1 || percent > 100" in demand_body
    assert "this->optional_pcb_data_[14]" in demand_body
    assert "this->emulate_optional_pcb_ = true;" in demand_body
    assert "this->send_optional_pcb_request();" in demand_body

    step_body = _function_body(source, "set_demand_control_step")
    assert "step > 4" in step_body
    assert "PanasonicCommand::setDemandControl(step)" in step_body
    assert "this->optional_pcb_data_[14]" in step_body
    assert "this->emulate_optional_pcb_ = true;" in step_body
    assert "this->send_optional_pcb_request();" in step_body

    sg_body = _function_body(source, "set_sg_ready_mode")
    assert "mode > 3" in sg_body
    assert (
        "PanasonicCommand::setByte6(this->optional_pcb_data_[6], mode, 0b11, 4)"
        in sg_body
    )
    assert "this->emulate_optional_pcb_ = true;" in sg_body
    assert "this->send_optional_pcb_request();" in sg_body

    buffer_body = _function_body(source, "set_buffer_temp")
    assert "temp < -78 || temp > 120" in buffer_body
    assert (
        "this->optional_pcb_data_[8] = PanasonicCommand::temp2hex(temp);" in buffer_body
    )
    assert "this->emulate_optional_pcb_ = true;" in buffer_body
    assert "this->send_optional_pcb_request();" in buffer_body

    room_body = _function_body(source, "set_z1_room_temp")
    assert "temp < -78 || temp > 120" in room_body
    assert (
        "this->optional_pcb_data_[10] = PanasonicCommand::temp2hex(temp);" in room_body
    )
    assert "this->emulate_optional_pcb_ = true;" in room_body
    assert "this->send_optional_pcb_request();" in room_body

    water_body = _function_body(source, "set_z1_water_temp")
    assert "temp < -78 || temp > 120" in water_body
    assert (
        "this->optional_pcb_data_[16] = PanasonicCommand::temp2hex(temp);" in water_body
    )
    assert "this->emulate_optional_pcb_ = true;" in water_body
    assert "this->send_optional_pcb_request();" in water_body

    # Remaining NTC temperature setters (bytes 7, 11, 15, 13)
    for byte, setter in (
        (7, "set_pool_temp"),
        (11, "set_z2_room_temp"),
        (15, "set_z2_water_temp"),
        (13, "set_solar_temp"),
    ):
        body = _function_body(source, setter)
        assert "temp < -78 || temp > 120" in body
        assert (
            f"this->optional_pcb_data_[{byte}] = PanasonicCommand::temp2hex(temp);"
            in body
        )
        assert "this->emulate_optional_pcb_ = true;" in body
        assert "this->send_optional_pcb_request();" in body

    # Byte 6 bit-field setters, preserving the neighbouring bits via setByte6
    for setter, check, byte6_call in (
        (
            "set_heat_cool_mode",
            "mode > 1",
            "setByte6(this->optional_pcb_data_[6], mode, 0b1, 7)",
        ),
        (
            "set_compressor_state",
            "state > 1",
            "setByte6(this->optional_pcb_data_[6], state, 0b1, 6)",
        ),
        (
            "set_external_thermostat_1",
            "state > 3",
            "setByte6(this->optional_pcb_data_[6], state, 0b11, 2)",
        ),
        (
            "set_external_thermostat_2",
            "state > 3",
            "setByte6(this->optional_pcb_data_[6], state, 0b11, 0)",
        ),
    ):
        body = _function_body(source, setter)
        assert check in body
        assert byte6_call in body
        assert "this->emulate_optional_pcb_ = true;" in body
        assert "this->send_optional_pcb_request();" in body

    send_body = _function_body(source, "send_optional_pcb_request")
    assert "PanasonicCommand::calcChecksum(message, message.size())" in send_body
    assert "this->queue_request(message);" in send_body
    assert "this->last_optional_pcb_ms_ = millis();" in send_body


def test_temp2hex_ntc_characteristic_formula():
    """temp2hex must use the HeishaMon NTC 6.5 kOhm approximation, unchanged."""
    commands_cpp = _read_file(COMMANDS_CPP_PATH)
    start = commands_cpp.index("uint8_t PanasonicCommand::temp2hex(float temp)")
    body = _body_after(commands_cpp, start)

    assert "temp > 120" in body
    assert "temp < -78" in body
    # NTC 6.5 kOhm characteristic constants (HeishaMon commands.cpp)
    assert "uint8_t Uref = 255;" in body
    assert "int constant = 3695;" in body
    assert "int R25 = 6340;" in body
    assert "uint8_t T25 = 25;" in body
    assert "int Rf = 6480;" in body
    assert "float K = 273.15;" in body
    assert "RT = R25 * exp(constant * (1 / (temp + K) - 1 / (T25 + K)))" in body
    assert "hextemp = Uref * (RT / (Rf + RT));" in body


def test_optional_pcb_response_is_accepted_and_handled():
    """UART parser must accept and cleanly handle 20-byte 0x50 Optional PCB replies."""
    header = _read_file(HEADER_PATH)
    assert "OPTIONAL_PCB" in _body_after(header, header.index("enum ResponseType"))

    source = _read_source()

    header_body = _body_after(
        source, source.index("bool PanasonicHeatpumpComponent::verify_message_header(")
    )
    assert "message[3] != 0x50" in header_body
    assert (
        "message[3] == 0x50 && total_expected != OPTIONAL_MESSAGE_SIZE" in header_body
    )

    length_body = _body_after(
        source, source.index("bool PanasonicHeatpumpComponent::check_response_length(")
    )
    assert "message[3] == 0x50" in length_body
    assert "message.size() == OPTIONAL_MESSAGE_SIZE" in length_body

    read_body = _body_after(
        source, source.index("ResponseType PanasonicHeatpumpComponent::read_response(")
    )
    assert "type == 0x50" in read_body
    assert "ResponseType::OPTIONAL_PCB" in read_body

    loop_body = _function_body(source, "loop")
    assert "case ResponseType::OPTIONAL_PCB:" in loop_body


OPT_BINARY_IDS = ["CONF_OPT0", "CONF_OPT2", "CONF_OPT4", "CONF_OPT5", "CONF_OPT6"]
OPT_TEXT_IDS = ["CONF_OPT1", "CONF_OPT3"]


def _id_list(source, marker):
    """Extract CONF_* identifiers from a bracketed list/block starting at marker."""
    body = _body_after(source, source.index(marker))
    return re.findall(r"CONF_(?:TOP|OPT|UART_CLIENT_TIMED_OUT)\w*", body)


def test_optional_pcb_entity_ids_match_types_and_enum():
    """OPT IDs must be appended after the TOP IDs in both TYPES and the C++ enum."""
    cases = [
        (
            BINARY_SENSOR_INIT_PATH,
            "TYPES = [",
            BINARY_SENSOR_HEADER_PATH,
            "enum BinarySensorIds",
            OPT_BINARY_IDS,
        ),
        (
            TEXT_SENSOR_INIT_PATH,
            "TYPES = [",
            TEXT_SENSOR_HEADER_PATH,
            "enum TextSensorIds",
            OPT_TEXT_IDS,
        ),
    ]
    for init_path, types_marker, header_path, enum_marker, opt_ids in cases:
        types_ids = _id_list(_read_file(init_path), types_marker)
        enum_ids = _id_list(_read_file(header_path), enum_marker)
        assert types_ids == enum_ids, "TYPES order and C++ enum order must be identical"
        assert (
            types_ids[-len(opt_ids) :] == opt_ids
        ), "OPT IDs must be appended at the end"


def test_optional_pcb_output_flags_decode_from_bytes_4_5():
    """OPT0-6 must decode from bytes 4/5 of the received Optional PCB response."""
    binary_cpp = _read_file(BINARY_SENSOR_CPP_PATH)
    binary_body = _body_after(
        binary_cpp,
        binary_cpp.index("void PanasonicHeatpumpBinarySensor::publish_new_state("),
    )
    assert "case BinarySensorIds::CONF_OPT0:" in binary_body
    assert "PanasonicDecode::getBit7(data[4]) == 1" in binary_body
    assert "case BinarySensorIds::CONF_OPT2:" in binary_body
    assert "PanasonicDecode::getBit4(data[4]) == 1" in binary_body
    assert "case BinarySensorIds::CONF_OPT4:" in binary_body
    assert "PanasonicDecode::getBit1(data[4]) == 1" in binary_body
    assert "case BinarySensorIds::CONF_OPT5:" in binary_body
    assert "PanasonicDecode::getBit0(data[4]) == 1" in binary_body
    assert "case BinarySensorIds::CONF_OPT6:" in binary_body
    assert "PanasonicDecode::getBit0(data[5]) == 1" in binary_body

    text_cpp = _read_file(TEXT_SENSOR_CPP_PATH)
    text_body = _body_after(
        text_cpp, text_cpp.index("void PanasonicHeatpumpTextSensor::publish_new_state(")
    )
    assert "case TextSensorIds::CONF_OPT1:" in text_body
    assert "PanasonicDecode::getBit6and5(data[4])" in text_body
    assert "case TextSensorIds::CONF_OPT3:" in text_body
    assert "PanasonicDecode::getBit3and2Raw(data[4])" in text_body
    assert "PanasonicDecode::MixingValve" in text_body


def test_optional_pcb_raw_bit_helpers():
    """The OPT bit extractors must be raw (no -1 offset), matching HeishaMon."""
    decode_cpp = _read_file(DECODE_CPP_PATH)
    assert "(input >> 5) & 0b11" in decode_cpp  # getBit6and5
    assert "(input >> 4) & 1" in decode_cpp  # getBit4
    assert "(input >> 2) & 0b11" in decode_cpp  # getBit3and2Raw
    assert "(input >> 1) & 1" in decode_cpp  # getBit1
    assert "return input & 1;" in decode_cpp  # getBit0


def test_optional_pcb_outputs_published_from_received_response():
    """The received Optional PCB response must be stored, echoed, and published."""
    header = _read_file(HEADER_PATH)
    assert "PUBLISH_OPTIONAL_PCB" in _body_after(header, header.index("enum LoopState"))
    assert "std::vector<uint8_t> heatpump_optional_pcb_message_;" in header
    assert (
        "std::vector<PanasonicHeatpumpEntity*> optional_pcb_binary_sensors_;" in header
    )
    assert "std::vector<PanasonicHeatpumpEntity*> optional_pcb_text_sensors_;" in header
    assert "void add_optional_pcb_binary_sensor(" in header
    assert "void add_optional_pcb_text_sensor(" in header

    source = _read_source()
    read_body = _body_after(
        source, source.index("ResponseType PanasonicHeatpumpComponent::read_response(")
    )
    assert "heatpump_optional_pcb_message_ = std::move(*message);" in read_body
    assert (
        "optional_pcb_data_[4] = this->heatpump_optional_pcb_message_[4];" in read_body
    )
    assert (
        "optional_pcb_data_[5] = this->heatpump_optional_pcb_message_[5];" in read_body
    )

    loop_body = _function_body(source, "loop")
    assert "case LoopState::PUBLISH_OPTIONAL_PCB:" in loop_body
    assert "optional_pcb_binary_sensors_" in loop_body
    assert "optional_pcb_text_sensors_" in loop_body
    assert "publish_new_state(this->heatpump_optional_pcb_message_)" in loop_body


def test_send_request_waits_for_active_heatpump_receive():
    """TX must queue through send_request and wait while receiving from heatpump."""
    header = _read_file(HEADER_PATH)
    assert "std::atomic<bool> heatpump_uart_receiving_{false};" in header

    source = _read_source()

    send_opt_body = _function_body(source, "send_optional_pcb_request")
    assert "this->queue_request(message);" in send_opt_body
    assert "write_array" not in send_opt_body

    receive_body = _body_after(
        source, source.index("bool PanasonicHeatpumpComponent::receive_from_uart(")
    )
    assert "ReceivingGuard" in receive_body
    assert "this->heatpump_uart_receiving_" in receive_body
    assert "uartComp == this->parent_" in receive_body

    send_body = _function_body(source, "send_request")
    assert "millis() - request_send_time_ < this->request_send_interval_" in send_body
    assert "this->heatpump_uart_receiving_.load(" in send_body
    assert send_body.index("this->heatpump_uart_receiving_.load(") < send_body.index(
        "xQueueReceive"
    )
