"""ARCHITECTURE 6.3 rule 3: a module imports another only through `<module>.public`."""

import grimp

from tests.architecture.boundaries import find_cross_module_violations


def _graph(*imports: tuple[str, str]) -> grimp.ImportGraph:
    g = grimp.ImportGraph()
    for importer, imported in imports:
        g.add_module(importer)
        g.add_module(imported)
        g.add_import(importer=importer, imported=imported)
    return g


def test_cross_module_import_outside_public_is_reported():
    g = grimp.ImportGraph()
    for m in [
        "kanakku.modules.ledger.commands",
        "kanakku.modules.identity.repository",
        "kanakku.modules.identity.public.queries",
    ]:
        g.add_module(m)
    g.add_import(
        importer="kanakku.modules.ledger.commands",
        imported="kanakku.modules.identity.repository",
    )
    g.add_import(
        importer="kanakku.modules.ledger.commands",
        imported="kanakku.modules.identity.public.queries",
    )
    assert find_cross_module_violations(g) == [
        "kanakku.modules.ledger.commands -> kanakku.modules.identity.repository"
    ]


def test_imports_inside_one_module_are_allowed():
    g = _graph(
        ("kanakku.modules.identity.router", "kanakku.modules.identity.commands"),
        ("kanakku.modules.identity.commands", "kanakku.modules.identity.repository"),
    )
    assert find_cross_module_violations(g) == []


def test_module_package_itself_and_public_lookalikes_are_not_public():
    g = _graph(
        ("kanakku.modules.ledger.commands", "kanakku.modules.identity"),
        ("kanakku.modules.ledger.queries", "kanakku.modules.identity.public_helpers"),
        ("kanakku.modules.ledger.queries", "kanakku.modules.identity.public"),
    )
    assert find_cross_module_violations(g) == [
        "kanakku.modules.ledger.commands -> kanakku.modules.identity",
        "kanakku.modules.ledger.queries -> kanakku.modules.identity.public_helpers",
    ]


def test_real_package_has_no_cross_module_violations():
    assert find_cross_module_violations(grimp.build_graph("kanakku")) == []
