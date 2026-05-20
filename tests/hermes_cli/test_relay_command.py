from types import SimpleNamespace


def test_main_accepts_relay_status(monkeypatch):
    from hermes_cli import main as main_mod

    received = {}

    def fake_cmd_relay(args):
        received["relay_action"] = args.relay_action

    monkeypatch.setattr(main_mod, "cmd_relay", fake_cmd_relay)
    monkeypatch.setattr("sys.argv", ["hermes", "relay", "status"])

    main_mod.main()

    assert received["relay_action"] == "status"


def test_main_accepts_relay_attach(monkeypatch):
    from hermes_cli import main as main_mod

    received = {}

    def fake_cmd_relay(args):
        received["relay_action"] = args.relay_action
        received["target"] = args.target
        received["relay_id"] = args.relay_id

    monkeypatch.setattr(main_mod, "cmd_relay", fake_cmd_relay)
    monkeypatch.setattr(
        "sys.argv",
        ["hermes", "relay", "attach", "telegram:-100123", "--relay-id", "@chanidev_bot"],
    )

    main_mod.main()

    assert received == {
        "relay_action": "attach",
        "target": "telegram:-100123",
        "relay_id": "@chanidev_bot",
    }


def test_relay_command_attach_dispatches(monkeypatch, capsys):
    from hermes_cli import relay as relay_mod

    called = {}

    def fake_attach_target(target: str, *, relay_id: str):
        called["target"] = target
        called["relay_id"] = relay_id
        return {
            "session_key": "agent:main:telegram:group:-100123",
            "relay_id": relay_id,
            "chat_id": "-100123",
            "platform": "telegram",
        }

    monkeypatch.setattr(relay_mod, "attach_target", fake_attach_target)

    exit_code = relay_mod.relay_command(
        SimpleNamespace(relay_action="attach", target="telegram:-100123", relay_id="")
    )

    out = capsys.readouterr().out

    assert exit_code == 0
    assert called == {"target": "telegram:-100123", "relay_id": ""}
    assert "attached" in out.lower()
    assert "all messages" in out.lower()
