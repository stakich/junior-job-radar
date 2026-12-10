import pytest

from app.it_roles import is_it_title


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        # Real titles from the Conga, Insurify and Bosch boards.
        ("Software Engineer I", True),
        ("Full-Stack Staff Software Engineer - Tech Lead", True),
        ("Site Reliability Engineer II", True),
        ("Senior Machine Learning Engineer", True),
        ("Senior Cloud Infrastructure Engineer", True),
        ("Senior Data Analytics Engineer", None),
        ("AI & Cloud Engineering Intern", True),
        ("Senior Product Manager", True),
        ("Customer Support Engineer II", True),
        ("Global Benefits Analyst", False),
        ("HR Associate / Payroll Specialist", False),
        ("KEY USER MANAGER – BOSCH POWER TOOLS", False),
        ("REGIONAL I2R BACKOFFICE COORDINATOR – HOME COMFORT DEPARTMENT", False),
        ("SALES REPRESENTATIVE – HVAC SYSTEMS (SOFIA REGION)", False),
        ("SALES TEAM LEAD, HOME COMFORT DEPARTMENT", False),
        ("Sales Engineer", False),
        # Bulgarian titles.
        ("Младши Python разработчик", True),
        ("Старши счетоводител", False),
        # Mixed or unclear titles are left to the AI analysis.
        ("Marketing Data Analyst", None),
        ("Mechanical Design Engineer", None),
        # Words inside other words do not match.
        ("Chairman Assistant", None),
        ("Salesforce Developer", True),
    ],
)
def test_title_rules(title, expected):
    assert is_it_title(title) is expected
