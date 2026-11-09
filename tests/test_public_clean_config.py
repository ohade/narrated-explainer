"""FIXTURE: preserve repository Gitleaks rules when scanning a staged inventory."""

import json

from test_public_clean import commit, fixture, invoke


def test_repository_secret_configuration_is_forwarded_to_the_scan(tmp_path):
    repo, base, deny, environment, scanner = fixture(tmp_path)
    (repo / ".gitleaks.toml").write_text('[extend]\nuseDefault = true\n')
    (repo / "model.txt").write_text("A verified public model digest.\n")
    commit(repo)
    # Model the observed default-rule false positive until the reviewed repo
    # configuration is supplied; no real credential scanner is replaced in release.
    scanner.write_text(scanner.read_text().replace(
        "sys.exit(1 if rows else 0)",
        "\nif '--config' not in sys.argv:\n"
        " p=next(pathlib.Path(sys.argv[2]).rglob('blob-*'))\n"
        " out.write_text(json.dumps([{'File':str(p),'StartLine':1,'Secret':'REDACTED'}]))\n"
        " sys.exit(1)\n"
        "sys.exit(1 if rows else 0)",
    ))
    result = invoke(repo, base, deny, tmp_path / "report.json", environment)
    assert result.returncode == 0, "The staged scan must retain the repository's reviewed Gitleaks configuration"
    arguments = json.loads(scanner.with_suffix(".args.json").read_text())
    assert arguments[arguments.index("--config") + 1] == str(repo / ".gitleaks.toml")
    assert "--redact" in arguments
