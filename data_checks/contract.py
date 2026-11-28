"""The expected shape of the six raw files: fields, kinds, nullability and value domains."""
from __future__ import annotations

# Per source: field name -> kind ("int" | "str" | "date" | "timestamp" | "bool").
FIELDS: dict[str, dict[str, str]] = {
    "user_signups": {
        "user_id": "int",
        "email": "str",
        "signup_date": "date",
        "company_size": "str",
        "industry": "str",
    },
    "marketing_attribution": {
        "user_id": "int",
        "channel": "str",
        "campaign": "str",
        "first_touch_date": "date",
    },
    "conversions": {
        "user_id": "int",
        "conversion_date": "date",
        "plan": "str",
        "mrr": "int",
        "signup_date": "date",
        "days_to_convert": "int",
        "used_real_time_collab": "bool",
    },
    "subscription_events": {
        "event_id": "int",
        "user_id": "int",
        "event_date": "date",
        "event_type": "str",
        "plan": "str",
        "mrr": "int",
        "previous_plan": "str",
        "previous_mrr": "int",
    },
    "feature_usage_events": {
        "timestamp": "timestamp",
        "user_id": "int",
        "feature_id": "int",
        "feature_name": "str",
        "event_type": "str",
    },
    "feature_releases": {
        "id": "int",
        "name": "str",
        "release_date": "date",
        "version": "str",
    },
}

# (source, field) -> the record event_types on which that field may be null.
# Any (source, field) not listed here may never be null.
NULL_ALLOWED: dict[tuple[str, str], frozenset[str]] = {
    ("subscription_events", "previous_plan"): frozenset({"subscription_started"}),
    ("subscription_events", "previous_mrr"): frozenset({"subscription_started"}),
    ("subscription_events", "plan"): frozenset({"subscription_cancelled"}),
}

COMPANY_SIZES = frozenset({"1-10", "11-50", "51-200", "201-1000", "1000+"})
INDUSTRIES = frozenset({"technology", "retail", "finance", "healthcare", "education", "manufacturing"})
PLANS = frozenset({"pro", "enterprise"})
SUBSCRIPTION_EVENT_TYPES = frozenset(
    {
        "subscription_started",
        "plan_upgraded",
        "plan_downgraded",
        "seats_expanded",
        "seats_contracted",
        "subscription_cancelled",
    }
)
USAGE_EVENT_TYPES = frozenset({"view", "use", "share"})
RELEASE_VERSIONS = frozenset({"v1.0", "v2.0"})

CAMPAIGNS_BY_CHANNEL: dict[str, frozenset[str]] = {
    "organic_search": frozenset({"seo_docs", "seo_blog", "seo_landing"}),
    "paid_search": frozenset({"google_generic", "google_competitor", "google_brand"}),
    "paid_social": frozenset({"linkedin_retargeting", "linkedin_cold", "meta_lookalike"}),
    "content_marketing": frozenset({"ebook_plg", "webinar_series", "newsletter"}),
    "referral": frozenset({"user_invite", "affiliate"}),
    "outbound": frozenset({"sdr_sequence_q1", "sdr_sequence_q2"}),
    "partner": frozenset({"integration_slack", "marketplace_aws"}),
}
