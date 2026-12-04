import yaml

from subagg.subscription.clash.clash import render_clash_subscription
from subagg.subscription.output import build_mihomo_yaml, validate_config_references


def test_clash_template_uses_one_manual_proxy_group():
    proxies = [
        {"name": "[high]node", "type": "ss", "server": "example.com", "port": 443, "cipher": "aes-128-gcm", "password": "test"},
        {"name": "[low]node", "type": "ss", "server": "example.net", "port": 443, "cipher": "aes-128-gcm", "password": "test"},
    ]
    rendered = render_clash_subscription(proxies)
    config = yaml.safe_load(rendered.output)

    assert rendered.skipped_nodes == []
    assert config["dns"]["ipv6"] is False
    assert config["proxy-groups"] == [{"name": "PROXY", "type": "select", "proxies": ["[high]node", "[low]node"]}]
    assert "cnip" in config["rule-providers"]
    assert config["rules"][-1] == "MATCH,PROXY"
    validate_config_references(config)


def test_clash_output_contains_single_manual_group():
    proxy = {"name": "[source]node", "type": "ss", "server": "example.com", "port": 443, "cipher": "aes-128-gcm", "password": "test"}
    output = build_mihomo_yaml([proxy])
    assert "name: PROXY" in output
    assert "type: select" in output
    assert "url-test" not in output


def test_empty_proxy_list_falls_back_to_direct_in_proxy_group():
    config = yaml.safe_load(build_mihomo_yaml([]))
    assert config["proxies"] == []
    assert config["proxy-groups"] == [{"name": "PROXY", "type": "select", "proxies": ["DIRECT"]}]
