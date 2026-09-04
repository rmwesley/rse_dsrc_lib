import importlib.util
import json
from typing import Any, ValuesView

from pycrate_asn1rt.asnobj_construct import CHOICE
from bidict import bidict

from ..globals import BASE_DIR

# AttributeAuthenticator uses attrList, see EN 15509
OBE_AUTH_CONTAINER_ALTERNATIVES = [
    "ATTRIBUTE_LIST",
]

# RndRSE comes from SessionTime (of type DateAndTime), see EN 15509
# Sadly, DateAndTime is not in EfcContainer...
# OBE_ACCESS_CONTAINER_ALTERNATIVES = [
#     "DATE_AND_TIME",
# ]

T_APDU_CONTAINER_ALTERNATIVES = [
    "ACTION_REQ",
    "ACTION_RESP",
    "SET_REQ",
    "SET_RESP",
    "GET_REQ",
    "GET_RESP",
    "BST",
    "VST",
]

ACTION_PARAMETER_CONTAINER_ALTERNATIVES = [
    "GET_STAMPED_REQ",
    "GET_STAMPED_RESP",
    "SET_MMI",
]

def validate_container(container:CHOICE):
    if not issubclass(type(container), CHOICE):
        raise TypeError("container must be a CHOICE, "
            f"got {type(container).__name__}")

def validate_conf_choice_ids_unicity(choice_ids: ValuesView[str]):
    if len(choice_ids) != len(set(choice_ids)):
        raise ValueError(f"CHOICE must contain unique identifiers for UPER decoding (reversal), not {choice_ids}")

def validate_choice_id_alternatives_conf(choice_ids_conf:bidict[str, str], alternative_names:list[str]):
    if set(choice_ids_conf.keys()) != set(alternative_names):
        raise ValueError(
            f"Invalid CHOICE ids config! Expected identifiers for {alternative_names}, "
            f"got {choice_ids_conf.keys()}"
        )
    validate_conf_choice_ids_unicity(choice_ids_conf.values())

def validate_obe_auth_config(obe_auth_choice_ids_conf):
    validate_choice_id_alternatives_conf(obe_auth_choice_ids_conf, OBE_AUTH_CONTAINER_ALTERNATIVES)

def validate_t_apdu_config(t_apdu_choice_ids_conf):
    validate_choice_id_alternatives_conf(t_apdu_choice_ids_conf, T_APDU_CONTAINER_ALTERNATIVES)

def validate_action_param_config(action_param_choice_ids_conf):
    validate_choice_id_alternatives_conf(action_param_choice_ids_conf, ACTION_PARAMETER_CONTAINER_ALTERNATIVES)

def encode(selector:str, value: str, container:CHOICE, choice_id_conf:bidict[str, str]) -> bytes:
    identifier = choice_id_conf[selector]
    choice_val = (identifier, value)
    container.set_val(choice_val)
    return container.to_uper()

def decode(uper_val:bytes, container:CHOICE, choice_id_conf:bidict[str, str]) -> tuple[str, tuple[str, Any]]:
    container.from_uper(uper_val)
    identifier, value = container.get_val()
    selector = choice_id_conf.inv[identifier]
    return selector, (identifier, value)

def decode_jval(uper_val:bytes, container:CHOICE, choice_id_conf:bidict[str, str]) -> dict:
    container.from_uper(uper_val)
    jval = container._to_jval()
    identifier = next(iter(jval))
    selector = choice_id_conf.inv[identifier]
    return selector, jval
    
class DsrcUperSerializer:
    def __init__(
        self,
        t_apdu_container: CHOICE,
        attr_container: CHOICE,
        obe_auth_choice_ids_conf: bidict[str, str],
        t_apdu_choice_ids_conf: bidict[str, str],
        action_param_choice_ids_conf: bidict[str, str],
    ):
        validate_obe_auth_config(obe_auth_choice_ids_conf)
        validate_t_apdu_config(t_apdu_choice_ids_conf)
        validate_action_param_config(action_param_choice_ids_conf)
        validate_container(t_apdu_container)
        validate_container(attr_container)

        self._t_apdu_container = t_apdu_container
        self._attr_container = attr_container
        self._obe_auth_choice_ids_conf = obe_auth_choice_ids_conf
        self._t_apdu_choice_ids_conf = t_apdu_choice_ids_conf
        self._action_param_choice_ids_conf = action_param_choice_ids_conf
        
    def encode_obe_auth_val(self, selector:str, attr_val) -> bytes:
        return encode(selector, attr_val, self._attr_container, self._obe_auth_choice_ids_conf)

    def decode_obe_auth_val(self, attr_uper:bytes) -> tuple[str, Any]:
        return decode(attr_uper, self._attr_container, self._obe_auth_choice_ids_conf)

    def decode_obe_auth_jval(self, attr_uper:bytes) -> dict:
        return decode_jval(attr_uper, self._attr_container, self._obe_auth_choice_ids_conf)

    def encode_t_apdu(self, selector: str, t_apdu_val: Any) -> bytes:
        return encode(selector, t_apdu_val, self._t_apdu_container, self._t_apdu_choice_ids_conf)

    def decode_t_apdu(self, t_apdu_uper: bytes) -> tuple[str, Any]:
        return decode(t_apdu_uper, self._t_apdu_container, self._t_apdu_choice_ids_conf)

    def decode_t_apdu_jval(self, t_apdu_uper: bytes) -> dict:
        return decode_jval(t_apdu_uper, self._t_apdu_container, self._t_apdu_choice_ids_conf)

    def encode_action_parameter(self, selector: str, action_param_val: Any) -> bytes:
        return encode(selector, action_param_val, self._attr_container, self._action_param_choice_ids_conf)

    def decode_action_parameter(self, action_param_uper: bytes) -> tuple[str, Any]:
        return decode(action_param_uper, self._attr_container, self._action_param_choice_ids_conf)

    def decode_action_parameter_jval(self, action_param_uper: bytes) -> dict:
        return decode_jval(action_param_uper, self._attr_container, self._action_param_choice_ids_conf)

def build_serializer(compilation_name: str):
    compile_dir = BASE_DIR / "local_file_storage" / "asn_compiles" / compilation_name

    with (compile_dir / "dsrc_selectors.json").open() as json_file:
        dsrc_selectors = json.load(json_file)

    with (compile_dir / "asn_conf.json").open() as json_file:
        asn_conf = json.load(json_file)

    compile_py_path = compile_dir / asn_conf["asn_compile_filename"]

    # Load generated ASN.1 Python module.
    module_name = compile_py_path.stem
    spec = importlib.util.spec_from_file_location(
        module_name,
        compile_py_path,
    )

    if spec is None or spec.loader is None:
        raise ImportError(
            f"Could not load ASN.1 compilation from {compile_py_path}"
        )

    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    # Get the ASN.1 class containing the CHOICE definitions.
    asn_class = getattr(module, asn_conf["class"])

    t_apdu_container = getattr(
        asn_class,
        asn_conf["t_apdu_container_name"],
    )

    attr_container = getattr(
        asn_class,
        asn_conf["attr_container_name"],
    )

    if not isinstance(t_apdu_container, CHOICE):
        raise TypeError(
            f"{asn_conf['t_apdu_container_name']} must be a CHOICE, "
            f"got {type(t_apdu_container).__name__}"
        )

    if not isinstance(attr_container, CHOICE):
        raise TypeError(
            f"{asn_conf['attr_container_name']} must be a CHOICE, "
            f"got {type(attr_container).__name__}"
        )

    return DsrcUperSerializer(
        t_apdu_container,
        attr_container,
        bidict(dsrc_selectors["OBE_AUTH_CONTAINER_ALTERNATIVES"]),
        bidict(dsrc_selectors["T_APDU_CONTAINER_ALTERNATIVES"]),
        bidict(dsrc_selectors["ACTION_PARAMETER_CONTAINER_ALTERNATIVES"]),
    )
