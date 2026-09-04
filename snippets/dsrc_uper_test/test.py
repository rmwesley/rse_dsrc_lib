
from rse_dsrc_app.dsrc_l7.dsrc_l7_uper_serialization import build_serializer

if __name__ == "__main__":
    uper_serializer = build_serializer("AXXES_EFC")
    # Hello World
    result = uper_serializer.decode_t_apdu(bytes.fromhex("05000F020D48656C6C6F2C20576F726C6421"))
    print(result)
    result = uper_serializer.decode_t_apdu(bytes.fromhex("1400020D48656C6C6F2C20576F726C6421"))
    print(result)
    # BST
    result = uper_serializer.decode_t_apdu(bytes.fromhex("80018800011169846A3D0001010100"))
    print(result)
    # VST
    result = uper_serializer.decode_t_apdu(bytes.fromhex("900003C1010206850041000202C1040206B28031000A8DC1070210B28031000A720202006802048A757746D11300070000"))
    print(result)
    encoded = uper_serializer.encode_t_apdu("BST", {'rsu': {'manufacturerid': 49, 'individualid': 273}, 'time': 1770285629, 'profile': 0, 'mandApplications': [{'aid': 1}], 'profileList': [0]})
    print(encoded.hex())
    encoded = uper_serializer.encode_t_apdu('ACTION_RESP', {'fill': (0, 1), 'eid': 0, 'responseParameter': ('octetstring', b'Hello, World!')})
    print(encoded.hex())