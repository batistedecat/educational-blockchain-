from bapicoin import crypto


def test_sign_and_verify():
    key = crypto.generate_private_key()
    public = crypto.public_key_from_private(key)
    signature = crypto.sign(key, b"hello")
    assert crypto.verify(public, b"hello", signature)
    assert not crypto.verify(public, b"hellO", signature)


def test_signature_from_other_key_fails():
    key, other = crypto.generate_private_key(), crypto.generate_private_key()
    signature = crypto.sign(other, b"hello")
    assert not crypto.verify(crypto.public_key_from_private(key), b"hello", signature)


def test_verify_rejects_garbage_input():
    assert not crypto.verify("zz", b"x", "00")
    assert not crypto.verify("00" * 32, b"x", "not hex")


def test_addresses():
    key = crypto.generate_private_key()
    address = crypto.address_from_private_key(key)
    assert crypto.is_valid_address(address)
    assert address == crypto.address_from_public_key(crypto.public_key_from_private(key))
    for bad in ["", "system", "bapi", "bapi" + "g" * 40, "xapi" + "0" * 40, None, 42]:
        assert not crypto.is_valid_address(bad)


def test_canonical_json_is_order_independent():
    assert crypto.canonical_json({"b": 1, "a": 2}) == crypto.canonical_json({"a": 2, "b": 1})
