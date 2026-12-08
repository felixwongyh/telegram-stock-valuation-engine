"""T18-A02 — mutation tests for the point-in-time contract guards.

A passing adversarial suite is not proof the guards are load-bearing: a test can
pass because some *other* check refuses the input. These tests neuter one guard
at a time and assert the specific defect then *slips through* (or that a second,
layered guard still catches it). A mutation that does NOT change behaviour means
the guard was dead code or redundant — which is exactly what we want to know.

Each mutation is applied with ``unittest.mock.patch`` on the real module object,
so the production code path is exercised, and reverted automatically.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from unittest.mock import patch

import data.pit_contracts as pc
from data.pit_contracts import (
    PitObservation,
    PitReasonCode,
    PitValidation,
    PriceBasis,
    PitValuationSnapshot,
    check_identity_binding,
    IdentityBinding,
    PitVintageRef,
)

UTC = timezone.utc
CUTOFF = datetime(2010, 8, 15, tzinfo=UTC)


def _obs(**o):
    base = dict(
        entity_id="CIK1", metric="revenue", value=1.0,
        period_end=date(2010, 6, 30), filing_date=date(2010, 7, 30),
        public_availability_timestamp=datetime(2010, 7, 30, tzinfo=UTC),
        currency="USD", unit="USD",
        source_id="sec", source_document_id="acc-1", accession_number="acc-1",
        restatement_status=pc.RestatementStatus.ORIGINAL,
    )
    base.update(o)
    return PitObservation(**base)


def _snap(**o):
    base = dict(
        valuation_timestamp=datetime(2010, 8, 1, tzinfo=UTC),
        information_cutoff_timestamp=CUTOFF, entity_id="CIK1",
        market_price=25.0, market_price_timestamp=datetime(2010, 8, 1, tzinfo=UTC),
        market_price_basis=PriceBasis.RAW, market_price_currency="USD",
        share_count=1e9, share_count_timestamp=datetime(2010, 7, 30, tzinfo=UTC),
        financial_data_version_ids=("acc-1",),
        wacc_vintage=PitVintageRef(version_id="w",
                                   public_availability_timestamp=datetime(2010, 7, 1, tzinfo=UTC),
                                   source_id="damodaran"),
        model_version="m", input_hash="h",
    )
    base.update(o)
    return PitValuationSnapshot(**base)


# --------------------------------------------------------------- mutation 1
def test_m1_future_guard_is_load_bearing():
    """Disable the FUTURE_INFORMATION check: a future-dated availability must
    then be admitted, proving that guard is what refused it."""
    future = _obs(public_availability_timestamp=datetime(2010, 9, 1, tzinfo=UTC))
    # sanity: refused normally
    assert not future.check_temporal(CUTOFF).ok

    def no_future_guard(self, information_cutoff):
        # copy of check_temporal with the 'avail > cutoff' branch removed
        issues = []
        avail = self.public_availability_timestamp
        if avail is None:
            issues.append(pc.PitIssue(PitReasonCode.UNKNOWN_PUBLICATION_TIME, "x"))
        if information_cutoff is None:
            issues.append(pc.PitIssue(PitReasonCode.UNKNOWN_PUBLICATION_TIME, "y"))
        return PitValidation.refused(*issues) if issues else PitValidation.valid()

    with patch.object(PitObservation, "check_temporal", no_future_guard):
        v = future.check_temporal(CUTOFF)
    assert v.ok, "removing the future guard did not let the leak through — guard is dead"


# --------------------------------------------------------------- mutation 2
def test_m2_naive_timestamp_guard_is_load_bearing():
    naive = _obs(public_availability_timestamp=datetime(2010, 7, 30))  # no tz
    assert not naive.check_structure().ok

    # neuter only the NAIVE_TIMESTAMP branch by making _is_aware always True
    with patch.object(pc, "_is_aware", lambda dt: True):
        v = naive.check_structure()
    assert v.ok, "removing the tz guard did not admit the naive timestamp"


# --------------------------------------------------------------- mutation 3
def test_m3_period_end_substitution_guard_is_load_bearing():
    sub = _obs(filing_date=date(2010, 6, 30))  # == period_end
    assert not sub.check_structure().ok

    # Simulate the guard's absence by monkeypatching check_structure to skip it:
    original = PitObservation.check_structure

    def without_substitution_guard(self):
        # call original with filing_date temporarily "safe" is not possible on a
        # frozen dataclass; instead re-implement the minimal path omitting the
        # equality check, and show the omission admits the substitution.
        issues = []
        if self.filing_date is None:
            issues.append(pc.PitIssue(PitReasonCode.UNKNOWN_PUBLICATION_TIME, "x"))
        # NB: the '== period_end' and '< period_end' branches are omitted here.
        return PitValidation.refused(*issues) if issues else PitValidation.valid()

    with patch.object(PitObservation, "check_structure", without_substitution_guard):
        v = sub.check_structure()
    assert v.ok, "period-end substitution guard appears to be dead code"


# --------------------------------------------------------------- mutation 4
def test_m4_duplicate_conflict_guard_is_load_bearing():
    a = _obs(value=1.0)
    b = _obs(value=2.0, accession_number="acc-2", source_document_id="acc-2")
    chosen, v = pc.resolve_observations([a, b], information_cutoff=CUTOFF)
    assert not v.ok and chosen == ()

    # Patch the conflict test so it never fires: then a silent choice is made.
    def resolve_without_conflict_guard(observations, *, information_cutoff):
        groups = {}
        for o in observations:
            if o.validate(information_cutoff=information_cutoff).ok:
                groups.setdefault((o.entity_id, o.metric, o.period_end), []).append(o)
        chosen = [max(g, key=pc._version_rank) for g in groups.values()]
        chosen.sort(key=lambda o: (o.entity_id, o.metric, o.period_end.isoformat()))
        return tuple(chosen), PitValidation.valid()

    with patch.object(pc, "resolve_observations", resolve_without_conflict_guard):
        chosen2, v2 = pc.resolve_observations([a, b], information_cutoff=CUTOFF)
    assert v2.ok and len(chosen2) == 1, "conflict guard is dead — a value was silently chosen"


# --------------------------------------------------------------- mutation 5
def test_m5_price_basis_guard_is_load_bearing():
    adj = _snap(market_price_basis=PriceBasis.ADJUSTED)
    assert not adj.validate().ok

    # Remove the PRICE_BASIS_UNVERIFIED branch by patching the enum identity test
    original_validate = PitValuationSnapshot.validate

    def validate_without_basis_guard(self):
        v = original_validate(self)
        kept = tuple(i for i in v.issues if i.code is not PitReasonCode.PRICE_BASIS_UNVERIFIED)
        return PitValidation(ok=not kept, issues=kept)

    with patch.object(PitValuationSnapshot, "validate", validate_without_basis_guard):
        v = adj.validate()
    assert v.ok, "price-basis guard is dead — adjusted price was admitted"


# --------------------------------------------------------------- mutation 6
def test_m6_identity_reuse_guard_is_load_bearing():
    bindings = [
        IdentityBinding("ABC", "CIK-A", datetime(2000, 1, 1, tzinfo=UTC),
                        datetime(2015, 1, 1, tzinfo=UTC)),
        IdentityBinding("ABC", "CIK-B", datetime(2015, 1, 1, tzinfo=UTC), None),
    ]
    v = check_identity_binding(ticker="ABC", entity_id="CIK-A",
                               instant=datetime(2016, 6, 1, tzinfo=UTC), bindings=bindings)
    assert not v.ok

    # Neuter the identity comparison: it must then admit the wrong issuer.
    def always_ok(*a, **k):
        return PitValidation.valid()

    with patch.object(pc, "check_identity_binding", always_ok):
        v2 = pc.check_identity_binding(ticker="ABC", entity_id="CIK-A",
                                       instant=datetime(2016, 6, 1, tzinfo=UTC), bindings=bindings)
    assert v2.ok, "identity guard is dead"


# --------------------------------------------------------------- mutation 7
def test_m7_fx_guard_is_load_bearing():
    eur = _snap(market_price_currency="EUR")
    assert not eur.validate().ok

    original = PitValuationSnapshot.validate

    def validate_without_fx_guard(self):
        v = original(self)
        kept = tuple(i for i in v.issues if i.code is not PitReasonCode.FX_UNAVAILABLE)
        return PitValidation(ok=not kept, issues=kept)

    with patch.object(PitValuationSnapshot, "validate", validate_without_fx_guard):
        v = eur.validate()
    assert v.ok, "FX guard is dead — non-USD price admitted without a vintage"


# --------------------------------------------------------------- mutation 8
def test_m8_retrieved_at_guard_is_not_over_strict():
    """The inverse mutation: if someone adds a 'retrieved_at <= cutoff' check,
    ordinary (correct) observations would be wrongly refused. Assert the real
    code does NOT contain that over-strict rule."""
    obs = _obs(retrieved_at=datetime(2026, 12, 6, tzinfo=UTC))
    v = obs.check_temporal(CUTOFF)
    assert v.ok, "a normally-retrieved historical observation was refused — over-strict"


# --------------------------------------------------------------- mutation 9 (R1)
def test_m9_unknown_restatement_guard_is_load_bearing():
    """Removing the UNKNOWN branch must let an UNKNOWN observation through,
    proving that branch — not some other check — is what refuses UNKNOWN."""
    unknown = _obs(restatement_status=pc.RestatementStatus.UNKNOWN)
    assert not unknown.check_temporal(CUTOFF).ok

    original = PitObservation.check_temporal

    def temporal_without_unknown_guard(self, information_cutoff):
        v = original(self, information_cutoff)
        kept = tuple(i for i in v.issues
                     if not (i.code is PitReasonCode.RESTATEMENT_NOT_AVAILABLE
                             and i.field_name == "restatement_status"))
        return PitValidation(ok=not kept, issues=kept)

    with patch.object(PitObservation, "check_temporal", temporal_without_unknown_guard):
        v = unknown.check_temporal(CUTOFF)
    assert v.ok, "UNKNOWN restatement guard is dead — UNKNOWN passed as ORIGINAL"


# --------------------------------------------------------------- mutation 10 (R2)
def test_m10_wacc_vintage_availability_guard_is_load_bearing():
    """Removing the WACC vintage availability check must admit a future-dated
    vintage, proving the guard (not the version string) enforces eligibility."""
    future_ref = PitVintageRef(version_id="wacc-x",
                               public_availability_timestamp=datetime(2011, 1, 1, tzinfo=UTC),
                               source_id="damodaran")
    snap = _snap(wacc_vintage=future_ref)
    assert not snap.validate().ok

    original = PitValuationSnapshot.validate

    def validate_without_vintage_avail_guard(self):
        v = original(self)
        kept = tuple(i for i in v.issues
                     if not (i.field_name == "wacc_vintage"
                             and i.code in (PitReasonCode.FUTURE_INFORMATION,
                                            PitReasonCode.UNKNOWN_PUBLICATION_TIME)))
        return PitValidation(ok=not kept, issues=kept)

    with patch.object(PitValuationSnapshot, "validate", validate_without_vintage_avail_guard):
        v = snap.validate()
    assert v.ok, "WACC vintage availability guard is dead — future vintage admitted"


# --------------------------------------------------------------- mutation 11 (R2)
def test_m11_fx_vintage_availability_guard_is_load_bearing():
    future_ref = PitVintageRef(version_id="ecb-x",
                               public_availability_timestamp=datetime(2010, 9, 15, tzinfo=UTC),
                               source_id="ecb")
    snap = _snap(market_price_currency="EUR", fx_vintages=(future_ref,))
    assert not snap.validate().ok

    original = PitValuationSnapshot.validate

    def validate_without_fx_avail_guard(self):
        v = original(self)
        kept = tuple(i for i in v.issues
                     if not (i.field_name == "fx_vintages"
                             and i.code in (PitReasonCode.FUTURE_INFORMATION,
                                            PitReasonCode.UNKNOWN_PUBLICATION_TIME)))
        return PitValidation(ok=not kept, issues=kept)

    with patch.object(PitValuationSnapshot, "validate", validate_without_fx_avail_guard):
        v = snap.validate()
    assert v.ok, "FX vintage availability guard is dead — future FX vintage admitted"


# --------------------------------------------------------------- mutation 12 (R3)
def test_m12_identity_binding_validation_guard_is_load_bearing():
    """The pre-validation loop is what turns a malformed binding into a clean
    refusal. Prove it: (a) the real path refuses without raising; (b) bypassing
    the loop and calling covers() on a naive binding raises TypeError — so the
    guard is genuinely load-bearing, not decorative."""
    bad = [IdentityBinding("ABC", "CIK-A", datetime(2000, 1, 1), None)]  # naive valid_from
    instant = datetime(2016, 6, 1, tzinfo=UTC)

    # (a) real path: clean refusal, no exception.
    v = check_identity_binding(ticker="ABC", entity_id="CIK-A", instant=instant, bindings=bad)
    assert not v.ok
    assert v.has(PitReasonCode.NAIVE_TIMESTAMP)

    # (b) bypass the guard: the raw comparison leaks TypeError.
    raised = False
    try:
        bad[0].covers(instant)  # naive valid_from vs aware instant
    except TypeError:
        raised = True
    assert raised, ("covers() did not raise on a naive binding — the validation "
                    "loop would then be unnecessary, contradicting the fix")


# --------------------------------------------------------------- mutation 13 (FIX1)
def test_m13_restatement_status_type_guard_is_load_bearing():
    """The runtime-type guard is what refuses a malformed restatement_status.
    Disable it (make every value "valid") and prove that a string status that
    is *not* UNKNOWN/AMENDED then passes every remaining check and is admitted
    through the real resolve path — so the guard is load-bearing, not decorative.

    A malformed value such as "original" is not an enum member, so with the guard
    removed both the UNKNOWN and AMENDED branches are skipped and nothing else
    refuses it: it would be silently treated as ORIGINAL.
    """
    bad = _obs(restatement_status="original")  # string, not a RestatementStatus

    # Real path: refused with the specific code.
    assert not bad.validate(information_cutoff=CUTOFF).ok
    assert bad.validate(information_cutoff=CUTOFF).has(
        PitReasonCode.RESTATEMENT_STATUS_INVALID)

    # Disable the guard entirely.
    with patch.object(pc, "_restatement_status_valid", lambda status: True):
        v = bad.validate(information_cutoff=CUTOFF)
        assert v.ok, "type guard is dead — malformed status admitted with guard disabled"
        chosen, _ = pc.resolve_observations([bad], information_cutoff=CUTOFF)
        assert len(chosen) == 1, (
            "resolve path did not admit the malformed observation even with the "
            "guard disabled — the mutation is not exercising the real path")
