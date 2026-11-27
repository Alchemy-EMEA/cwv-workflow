from pathlib import Path

from cwv import config

EXAMPLE = Path(__file__).parent.parent / "sites" / "example.yaml"


def test_example_loads():
    s = config.load(EXAMPLE)
    assert s.name == "example" and s.url("/blog") == "https://www.example.com/blog"
    assert ("detail", "/products/example-product") in s.targets()
    assert s.targets("homepage") == [("homepage", "/")]


def test_type_of_rules_then_segment():
    s = config.load(EXAMPLE)
    assert s.type_of("/products/widget") == "product-detail"
    assert s.type_of("/about/team") == "about/*"
    assert s.type_of("/") == "homepage"
