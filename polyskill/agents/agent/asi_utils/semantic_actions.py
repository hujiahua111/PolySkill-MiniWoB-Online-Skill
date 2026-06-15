"""Semantic element-location actions for BrowserGym action programs.

BrowserGym executes action code with a global Playwright ``page`` object. During
observation extraction it marks actionable DOM nodes with the BrowserGym ``bid``
attribute and configures Playwright's test-id lookup to use that same attribute.
These helpers therefore resolve a semantic Playwright locator to the current
BrowserGym ``bid`` attribute, then delegate to the standard BrowserGym actions.
"""


_BROWSERGYM_BID_ATTR = "bid"


def locate_element(
    role: str | None = None,
    name_contains: str | None = None,
    text_contains: str | None = None,
    exact: bool = False,
    index: int = 0,
) -> str:
    """Locate an element on the current page by semantic role, label, or text and return its current BrowserGym bid.

    Examples:
        locate_element(role="textbox", name_contains="search")
        locate_element(role="button", name_contains="Submit")
        locate_element(text_contains="Username")
    """
    import re

    query = name_contains or text_contains or ""
    role_norm = _normalize_role(role)

    def _pattern(value: str):
        return value if exact else re.compile(re.escape(value), re.IGNORECASE)

    def _matches(value: str | None, needle: str) -> bool:
        if not needle:
            return True
        if value is None:
            return False
        haystack = str(value)
        if exact:
            return haystack == needle
        return needle.lower() in haystack.lower()

    def _bid_from_locator(locator):
        if locator.count() <= index:
            return None
        elem = locator.nth(index)
        try:
            elem.scroll_into_view_if_needed(timeout=500)
        except Exception:
            pass

        try:
            value = elem.get_attribute(_BROWSERGYM_BID_ATTR, timeout=500)
        except Exception:
            value = None
        if value:
            return str(value)

        try:
            value = elem.evaluate(
                """el => {
                    const direct = el.getAttribute('bid');
                    if (direct) return direct;
                    const child = el.querySelector('[bid]');
                    if (child) {
                        return child.getAttribute('bid');
                    }
                    const parent = el.closest('[bid]');
                    if (parent) {
                        return parent.getAttribute('bid');
                    }
                    return '';
                }"""
            )
        except Exception:
            value = None
        return str(value) if value else None

    dom_candidates = _semantic_bid_candidates_from_dom()
    matches = []
    for item in dom_candidates:
        item_role = _normalize_role(item.get("role"))
        role_ok = not role_norm or item_role == role_norm
        fields = [
            item.get("name"),
            item.get("label"),
            item.get("placeholder"),
            item.get("text"),
            item.get("value"),
            item.get("aria_label"),
            item.get("title"),
            item.get("tag"),
        ]
        query_ok = not query or any(_matches(field, query) for field in fields)
        if role_ok and query_ok:
            score = 0
            if role_norm and item_role == role_norm:
                score += 20
            if query:
                for field in fields:
                    if field and _matches(field, query):
                        score += 10
                        if exact and str(field) == query:
                            score += 5
                        break
            matches.append((score, item))
    if matches:
        matches.sort(key=lambda pair: pair[0], reverse=True)
        if len(matches) > index:
            return str(matches[index][1]["bid"])

    candidates = []
    if role:
        if query:
            candidates.append(page.get_by_role(role_norm or role, name=_pattern(query)))
        candidates.append(page.get_by_role(role_norm or role))
    if query:
        candidates.extend(
            [
                page.get_by_label(_pattern(query)),
                page.get_by_placeholder(_pattern(query)),
                page.get_by_text(_pattern(query)),
            ]
        )
        if role and role.lower() in {"textbox", "input", "textarea"}:
            lowered = query.lower()
            xpath = (
                "xpath=//*[contains(translate(normalize-space(.), "
                "'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), "
                f"{repr(lowered)})]/following::input[1]"
            )
            candidates.append(page.locator(xpath))

    for locator in candidates:
        bid = _bid_from_locator(locator)
        if bid:
            return bid

    raise ValueError(
        f"Could not locate element role={role!r}, name_contains={name_contains!r}, "
        f"text_contains={text_contains!r}, index={index!r}"
    )


def locate_elements(
    role: str | None = None,
    name_contains: str | None = None,
    text_contains: str | None = None,
    limit: int = 10,
) -> list[str]:
    """Locate matching elements semantically and return their current BrowserGym bids.

    Examples:
        locate_elements(role="checkbox")
        locate_elements(role="button", name_contains="Add")
    """
    bids = []
    for i in range(limit):
        try:
            bids.append(
                locate_element(
                    role=role,
                    name_contains=name_contains,
                    text_contains=text_contains,
                    index=i,
                )
            )
        except Exception:
            break
    return bids


def fill_located(
    value: str,
    role: str | None = "textbox",
    name_contains: str | None = None,
    text_contains: str | None = None,
    index: int = 0,
):
    """Locate a form field semantically and fill it with a value.

    Examples:
        fill_located("laptop", role="textbox", name_contains="search")
        fill_located("alice", role="textbox", name_contains="username")
    """
    bid = locate_element(
        role=role,
        name_contains=name_contains,
        text_contains=text_contains,
        index=index,
    )
    fill(bid, value)


def click_located(
    role: str | None = "button",
    name_contains: str | None = None,
    text_contains: str | None = None,
    index: int = 0,
):
    """Locate an element semantically and click it.

    Examples:
        click_located(role="button", name_contains="Submit")
        click_located(text_contains="OK")
    """
    bid = locate_element(
        role=role,
        name_contains=name_contains,
        text_contains=text_contains,
        index=index,
    )
    click(bid)


def select_option_located(
    option: str,
    role: str | None = "combobox",
    name_contains: str | None = None,
    text_contains: str | None = None,
    index: int = 0,
):
    """Locate a select/combobox semantically and select an option.

    Examples:
        select_option_located("Croatia", role="combobox")
        select_option_located("Large", role="combobox", name_contains="size")
    """
    bid = locate_element(
        role=role,
        name_contains=name_contains,
        text_contains=text_contains,
        index=index,
    )
    select_option(bid, option)


def _normalize_role(role: str | None) -> str | None:
    if role is None:
        return None
    role = str(role).strip().lower()
    aliases = {
        "input": "textbox",
        "text": "textbox",
        "text-input": "textbox",
        "textarea": "textbox",
        "select": "combobox",
        "dropdown": "combobox",
        "option-list": "combobox",
        "submit": "button",
    }
    return aliases.get(role, role)


def _semantic_bid_candidates_from_dom() -> list[dict]:
    """Return semantic metadata for elements carrying BrowserGym bid attributes."""
    try:
        return page.locator("[bid]").evaluate_all(
            """els => {
                function bidOf(el) {
                    return el.getAttribute('bid') || '';
                }
                function textOf(el) {
                    return (el.innerText || el.textContent || '').trim().replace(/\\s+/g, ' ');
                }
                function labelFor(el) {
                    const id = el.getAttribute('id');
                    const aria = el.getAttribute('aria-labelledby');
                    if (aria) {
                        const text = aria.split(/\\s+/).map(x => {
                            const node = document.getElementById(x);
                            return node ? textOf(node) : '';
                        }).filter(Boolean).join(' ');
                        if (text) return text;
                    }
                    if (id) {
                        const labels = Array.from(document.querySelectorAll(`label[for="${CSS.escape(id)}"]`));
                        const text = labels.map(textOf).filter(Boolean).join(' ');
                        if (text) return text;
                    }
                    const wrapping = el.closest('label');
                    if (wrapping) {
                        const text = textOf(wrapping);
                        if (text) return text;
                    }
                    const parent = el.parentElement;
                    if (parent) {
                        const before = [];
                        for (const child of Array.from(parent.childNodes)) {
                            if (child === el) break;
                            const text = (child.innerText || child.textContent || '').trim().replace(/\\s+/g, ' ');
                            if (text) before.push(text);
                        }
                        if (before.length) return before.join(' ');
                    }
                    return '';
                }
                function roleOf(el) {
                    const explicit = el.getAttribute('role');
                    if (explicit) return explicit;
                    const tag = el.tagName.toLowerCase();
                    const type = (el.getAttribute('type') || '').toLowerCase();
                    if (tag === 'textarea') return 'textbox';
                    if (tag === 'select') return 'combobox';
                    if (tag === 'button') return 'button';
                    if (tag === 'a' && el.getAttribute('href')) return 'link';
                    if (tag === 'input') {
                        if (['button', 'submit', 'reset'].includes(type)) return 'button';
                        if (type === 'checkbox') return 'checkbox';
                        if (type === 'radio') return 'radio';
                        return 'textbox';
                    }
                    return tag;
                }
                return els.map(el => ({
                    bid: bidOf(el),
                    role: roleOf(el),
                    tag: el.tagName.toLowerCase(),
                    type: (el.getAttribute('type') || '').toLowerCase(),
                    name: el.getAttribute('aria-label') || el.getAttribute('name') || '',
                    aria_label: el.getAttribute('aria-label') || '',
                    title: el.getAttribute('title') || '',
                    label: labelFor(el),
                    placeholder: el.getAttribute('placeholder') || '',
                    value: el.getAttribute('value') || el.value || '',
                    text: textOf(el),
                })).filter(x => x.bid);
            }"""
        )
    except Exception:
        return []
