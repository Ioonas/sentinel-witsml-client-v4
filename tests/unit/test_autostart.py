from shared.autostart import RUN_KEY, VALUE_NAME, Autostart


class FakeRegistry:
    def __init__(self):
        self.values = {}

    def get(self, key, name):
        return self.values.get((key, name))

    def set(self, key, name, value):
        self.values[(key, name)] = value

    def delete(self, key, name):
        self.values.pop((key, name), None)


def test_enable_writes_quoted_command_and_disable_removes_it():
    reg = FakeRegistry()
    a = Autostart(reg, command=r"C:\Program Files\Sentinel\Sentinel.exe")
    assert a.supported and not a.is_enabled()
    a.set_enabled(True)
    assert reg.values[(RUN_KEY, VALUE_NAME)] == '"C:\\Program Files\\Sentinel\\Sentinel.exe" --al-iniciar'
    assert a.is_enabled()
    a.set_enabled(False)
    assert not a.is_enabled()


def test_unsupported_platform_is_a_noop():
    a = Autostart(None, command="x")
    assert not a.supported and not a.is_enabled()
    a.set_enabled(True)
    assert not a.is_enabled()


def test_enabled_only_if_it_points_to_this_app():
    reg = FakeRegistry()
    reg.set(RUN_KEY, VALUE_NAME, '"C:\\otra\\vieja.exe"')
    assert not Autostart(reg, command="C:\\nueva\\Sentinel.exe").is_enabled()
