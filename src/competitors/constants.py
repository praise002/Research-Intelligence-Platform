"""Words in a page address that decide how useful the page is."""

PRICING_SEGMENTS = frozenset({"pricing", "price", "prices", "plans"})
PRODUCT_SEGMENTS = frozenset(
    {"product", "products", "feature", "features", "platform", "solutions"}
)
NEWS_SEGMENTS = frozenset(
    {
        "changelog",
        "releases",
        "release-notes",
        "whats-new",
        "updates",
        "news",
        "newsroom",
        "press",
        "blog",
    }
)
# Careers, contact, login and legal pages. Whole segments only, so an article
# such as /blog/privacy-first-payments is kept.
EXCLUDED_SEGMENTS = frozenset(
    {
        "careers",
        "career",
        "jobs",
        "contact",
        "contact-us",
        "login",
        "log-in",
        "logout",
        "signin",
        "sign-in",
        "signup",
        "sign-up",
        "register",
        "legal",
        "privacy",
        "privacy-policy",
        "terms",
        "terms-of-service",
        "terms-of-use",
        "terms-and-conditions",
        "tos",
        "cookies",
        "cookie-policy",
        "gdpr",
        "imprint",
        "dpa",
    }
)
EXCLUDED_HOST_LABELS = frozenset({"careers", "jobs", "login", "signin", "auth"})
# Two-letter paths that are languages. "ai" and "go" are product pages.
LANGUAGE_CODES = frozenset(
    "af ar az bg bn bs ca cs cy da de el en es et eu fa fi fil fr ga gl he hi hr hu "
    "id is it ja ka kk ko lb lt lv mk ms mt nb nl nn no pl pt ro ru sk sl sq sr sv "
    "sw th tl tr uk ur uz vi zh".split()
)
