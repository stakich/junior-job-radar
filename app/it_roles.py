import re


# Title words that mark an IT role. Product managers and technical support count as IT.
IT_TITLE = re.compile(
    r"\b(?:software|developer|programmer|devops|site reliability|sre|"
    r"data (?:engineer|scientist|analyst)|machine learning|ml|ai|"
    r"front[- ]?end|back[- ]?end|full[- ]?stack|cloud|qa|quality assurance|test automation|"
    r"cyber ?security|security engineer|it support|technical support|support engineer|"
    r"system administrator|sysadmin|network engineer|database|product manager|product owner|"
    r"разработчик|програмист|софтуер\w*)\b",
    re.IGNORECASE,
)
# Title words that mark a role outside IT. Key users of ERP systems count as business roles.
NOT_IT_TITLE = re.compile(
    r"\b(?:sales|account (?:manager|executive)|business development|hr|human resources|payroll|"
    r"recruit\w*|talent acquisition|benefits|accountant|accounting|bookkeep\w*|finance|legal|"
    r"marketing|back ?office|office manager|receptionist|customer service|warehouse|driver|"
    r"key user|продажби|търговски|счетоводител|човешки ресурси)\b",
    re.IGNORECASE,
)


def is_it_title(title: str) -> bool | None:
    """True or False when the title alone decides, None when it is unclear or mixed."""
    it_role = IT_TITLE.search(title) is not None
    not_it_role = NOT_IT_TITLE.search(title) is not None
    if it_role != not_it_role:
        return it_role
    return None
