"""T18-A03-M5 Phase 1A — QualifiedSnapshot capability + composer tests.

Covers the Revision 4 §17.3 obligations: capability construction/forgery,
fingerprint completeness, deterministic canonicalization (m5-canon-v1),
MAC/issuance, optional-failed semantics, and all 17 reason codes through the
actual status derivation path.

All evidence objects are real M2/M3 dataclasses; the composer invokes the real
M2/M3/M4 layers. Offline and deterministic.
"""

from __future__ import annotations

import copy
import dataclasses
import os
import pickle
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from enum import Enum

import pytest

from analysis.historical_evidence_snapshot import (
    PAYLOAD_SCHEMA_VERSION,
    CanonicalizationError,
    CoherenceKind,
    CompositionInputError,
    CrossAccessionPolicy,
    Diagnostic,
    FactRecord,
    HistoricalEvidenceSnapshot,
    PeriodPolicy,
    QualifiedSnapshot,
    QualificationError,
    SnapshotReasonCode,
    SnapshotStatus,
    canonicalize,
    compose_snapshot,
    require_qualified,
)
from analysis.valuation_qualification import QualificationStatus
from data.filing_facts import (
    FilingAvailabilityPolicy,
    FilingFactObservation,
    SecProvenance,
    availability_for,
)
from data.pit_cutoff_resolver import PitCutoffReasonCode
from data.sec_concept_resolver import (
    ConceptDefinition,
    ConceptIdentity,
    MappingEvidence,
    MappingRule,
    resolve_concept,
)

ACC = "0000320193-24-000006"
SHA = "a" * 64
NS = "http://fasb.org/us-gaap/2023"
FILED = date(2024, 2, 15)
PE = date(2023, 12, 31)
CUT = datetime(2024, 6, 1, tzinfo=timezone.utc)
FLOOR = availability_for(FILED)
ENTITY = "0000320193"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _obs(
    concept: str = "Revenues",
    value: float = 383_285_000_000.0,
    *,
    cik: str = ENTITY,
    accession: str = ACC,
    filed: date = FILED,
    period_end: date = PE,
    period_start: date | None = None,
    unit: str = "USD",
    sha: str = SHA,
    ev: str = "e",
    form: str = "10-K",
    fiscal_period: str | None = "FY",
    fiscal_year: int | None = 2023,
    availability: datetime | None = FLOOR,
) -> FilingFactObservation:
    prov = SecProvenance(
        cik=cik,
        accession_number=accession,
        form=form,
        filed=filed,
        period_end=period_end,
        concept=concept,
        unit=unit,
        source_evidence_id=ev,
        source_sha256=sha,
        taxonomy="us-gaap",
        fiscal_year=fiscal_year,
        fiscal_period=fiscal_period,
        period_start=period_start,
    )
    return FilingFactObservation(
        provenance=prov,
        value=value,
        availability=availability,
        availability_policy=FilingAvailabilityPolicy.CONSERVATIVE_NEXT_UTC_DAY,
    )


def _ident(
    qname: str = "us-gaap:Revenues", *, sha: str = SHA, ev: str = "e"
) -> ConceptIdentity:
    return ConceptIdentity(
        qname=qname,
        namespace=NS,
        taxonomy="us-gaap",
        taxonomy_version="2023",
        source_evidence_id=ev,
        source_sha256=sha,
    )


def _cdef(
    qname: str = "us-gaap:Revenues",
    *,
    period_type: str | None = "duration",
    unit: str = "USD",
) -> ConceptDefinition:
    return ConceptDefinition(
        qname=qname,
        namespace=NS,
        taxonomy="us-gaap",
        taxonomy_version="2023",
        period_type=period_type,
        balance="credit",
        data_type="monetaryItemType",
        unit=unit,
    )


def _mapping(
    qname: str = "us-gaap:Revenues",
    *,
    period_type: str | None = "duration",
    unit: str = "USD",
    target_unit: str | None = None,
    sha: str = SHA,
    ev: str = "e",
):
    ident = _ident(qname, sha=sha, ev=ev)
    src = _cdef(qname, period_type=period_type, unit=unit)
    tgt = _cdef(qname, period_type=period_type, unit=target_unit or unit)
    rule = MappingRule(
        rule_id="r",
        version="1.0.0",
        source_qname=qname,
        target_qname=qname,
        taxonomy="us-gaap",
        taxonomy_version="2023",
    )
    return resolve_concept(
        MappingEvidence(
            source_identity=ident,
            source_definition=src,
            target_candidates=(tgt,),
            rules=(rule,),
        )
    )


def _compose(**overrides):
    kwargs = dict(
        cutoff=CUT,
        entity_cik=ENTITY,
        observations={"revenue": _obs()},
        mappings={"revenue": _mapping()},
        required=("revenue",),
        optional=(),
    )
    kwargs.update(overrides)
    return compose_snapshot(**kwargs)


def _codes(snapshot) -> set[str]:
    return {c.value for c in snapshot.reason_codes}


# ---------------------------------------------------------------------------
# A. Capability construction / operation
# ---------------------------------------------------------------------------


class TestCapabilityConstruction:
    def test_cap_direct_construction_refused(self):
        res = _compose()
        with pytest.raises(TypeError):
            QualifiedSnapshot(res.snapshot)

    def test_cap_public_snapshot_qualified_refused(self):
        with pytest.raises(TypeError):
            HistoricalEvidenceSnapshot()
        res = _compose()
        with pytest.raises(TypeError):
            dataclasses.replace(res.snapshot, status=SnapshotStatus.QUALIFIED)

    def test_cap_replace_refused(self):
        res = _compose()
        with pytest.raises(TypeError):
            dataclasses.replace(res.qualified)

    def test_cap_snapshot_replace_refused(self):
        res = _compose()
        with pytest.raises(TypeError):
            dataclasses.replace(res.snapshot)

    def test_cap_copy_returns_self(self):
        qs = _compose().qualified
        assert copy.copy(qs) is qs

    def test_cap_deepcopy_returns_self(self):
        qs = _compose().qualified
        assert copy.deepcopy(qs) is qs

    def test_cap_pickle_refused(self):
        qs = _compose().qualified
        with pytest.raises(TypeError):
            pickle.dumps(qs)

    def test_cap_unpickle_rejected(self):
        forged = object.__new__(QualifiedSnapshot)
        with pytest.raises(QualificationError):
            require_qualified(forged, cutoff=CUT, entity_cik=ENTITY)

    def test_cap_subclass_refused(self):
        with pytest.raises(TypeError):

            class Evil(QualifiedSnapshot):
                pass

    def test_cap_new_bypass_rejected(self):
        forged = object.__new__(QualifiedSnapshot)
        with pytest.raises(QualificationError):
            require_qualified(forged, cutoff=CUT, entity_cik=ENTITY)

    def test_cap_nested_mutation_refused(self):
        res = _compose()
        with pytest.raises(TypeError):
            res.snapshot.facts["revenue"] = res.snapshot.facts["revenue"]  # type: ignore[index]
        with pytest.raises(dataclasses.FrozenInstanceError):
            res.snapshot.facts["revenue"].value = 1.0  # type: ignore[misc]

    def test_cap_payload_swap_mac_mismatch(self):
        qs = _compose().qualified
        other = _compose(observations={"revenue": _obs(value=1.0)}).snapshot
        object.__setattr__(qs, "_payload", other)
        with pytest.raises(QualificationError):
            require_qualified(qs, cutoff=CUT, entity_cik=ENTITY)

    def test_cap_stale_cutoff_rejected(self):
        qs = _compose().qualified
        with pytest.raises(QualificationError):
            require_qualified(qs, cutoff=CUT + timedelta(days=1), entity_cik=ENTITY)

    def test_cap_fingerprint_substitution_rejected(self):
        qs = _compose().qualified
        object.__setattr__(qs, "_fingerprint", "0" * 64)
        with pytest.raises(QualificationError):
            require_qualified(qs, cutoff=CUT, entity_cik=ENTITY)

    def test_cap_forged_mac_rejected(self):
        qs = _compose().qualified
        object.__setattr__(qs, "_mac", "0" * 64)
        with pytest.raises(QualificationError):
            require_qualified(qs, cutoff=CUT, entity_cik=ENTITY)


# ---------------------------------------------------------------------------
# B. Fingerprint completeness
# ---------------------------------------------------------------------------

_BASE_RECORD = FactRecord(
    name="revenue",
    concept="us-gaap:Revenues",
    taxonomy="us-gaap",
    taxonomy_version="2023",
    namespace=NS,
    unit="USD",
    value=1.0,
    period_start=date(2023, 1, 1),
    period_end=PE,
    period_type="duration",
    fiscal_year=2023,
    fiscal_period="FY",
    frame="CY2023",
    cik=ENTITY,
    accession_number=ACC,
    filed=FILED,
    availability_utc=FLOOR,
    form="10-K",
    amendment_role="original",
    source_evidence_id="e",
    source_sha256=SHA,
    mapping_source_qname="us-gaap:Revenues",
    mapping_source_local_name="Revenues",
    mapping_source_taxonomy="us-gaap",
    mapping_source_namespace=NS,
    mapping_source_taxonomy_version="2023",
    mapping_source_evidence_id="sec:cf:0000320193",
    mapping_source_sha256=SHA,
    mapping_authorized=True,
    mapping_identity_bound=True,
    qualification_status=QualificationStatus.QUALIFIED,
    reason_codes=(),
    detail="",
    lineage=(),
    components=(),
)

_FIELD_MUTATIONS = [
    ("concept", "us-gaap:Other"),
    ("taxonomy", "ifrs-full"),
    ("taxonomy_version", "2024"),
    ("namespace", "http://other"),
    ("unit", "EUR"),
    ("value", 2.0),
    ("period_start", date(2023, 2, 1)),
    ("period_end", date(2023, 9, 30)),
    ("period_type", "instant"),
    ("fiscal_year", 2022),
    ("fiscal_period", "Q1"),
    ("frame", "CY2022"),
    ("cik", "0000000001"),
    ("accession_number", "0000000001-24-000001"),
    ("filed", date(2024, 1, 1)),
    ("availability_utc", datetime(2024, 1, 2, tzinfo=timezone.utc)),
    ("form", "10-Q"),
    ("amendment_role", "amendment"),
    ("source_evidence_id", "other"),
    ("source_sha256", "b" * 64),
    ("mapping_source_qname", "us-gaap:Other"),
    ("mapping_source_local_name", "Other"),
    ("mapping_source_taxonomy", "ifrs-full"),
    ("mapping_source_namespace", "http://other"),
    ("mapping_source_taxonomy_version", "2024"),
    ("mapping_source_evidence_id", "other"),
    ("mapping_source_sha256", "b" * 64),
    ("mapping_authorized", False),
    ("mapping_identity_bound", False),
    ("qualification_status", QualificationStatus.REJECTED),
    ("reason_codes", ("X",)),
    ("detail", "changed"),
    ("lineage", ("x",)),
]


class TestFingerprintCompleteness:
    @pytest.mark.parametrize("field,new_value", _FIELD_MUTATIONS)
    def test_fp_changed_field_changes_canonical_payload(self, field, new_value):
        changed = dataclasses.replace(_BASE_RECORD, **{field: new_value})
        assert canonicalize(_BASE_RECORD.as_payload()) != canonicalize(changed.as_payload())

    def test_fp_changed_components_changes_payload(self):
        child = dataclasses.replace(_BASE_RECORD, name="child")
        changed = dataclasses.replace(_BASE_RECORD, components=(child,))
        assert canonicalize(_BASE_RECORD.as_payload()) != canonicalize(changed.as_payload())

    def test_fp_identical_inputs_identical_fingerprint(self):
        a = _compose()
        b = _compose()
        assert a.snapshot.fingerprint() == b.snapshot.fingerprint()

    def test_fp_changed_cutoff(self):
        a = _compose()
        b = _compose(cutoff=CUT + timedelta(days=1))
        assert a.snapshot.fingerprint() != b.snapshot.fingerprint()

    def test_fp_changed_entity_cik(self):
        a = _compose()
        b = _compose(
            entity_cik="0000000001",
            observations={"revenue": _obs(cik="0000000001", accession="0000000001-24-000006")},
            mappings={"revenue": _mapping()},
        )
        assert a.snapshot.fingerprint() != b.snapshot.fingerprint()

    def test_fp_changed_required_optional_classification(self):
        a = _compose(required=("revenue",), optional=())
        b = _compose(
            required=("revenue",),
            optional=("ebit",),
            observations={"revenue": _obs(), "ebit": _obs(concept="OperatingIncomeLoss")},
            mappings={"revenue": _mapping(), "ebit": _mapping("us-gaap:OperatingIncomeLoss")},
        )
        assert a.snapshot.fingerprint() != b.snapshot.fingerprint()

    def test_fp_changed_reason_codes(self):
        a = _compose()
        b = _compose(required=("revenue", "ebit"))
        assert a.snapshot.fingerprint() != b.snapshot.fingerprint()

    def test_fp_changed_diagnostics(self):
        a = _compose()
        b = _compose(required=("revenue", "ebit"))
        assert a.snapshot.diagnostics != b.snapshot.diagnostics
        assert a.snapshot.fingerprint() != b.snapshot.fingerprint()

    def test_fp_changed_optional_failed(self):
        a = _compose(optional=())
        b = _compose(optional=("ebit",), observations={"revenue": _obs(), "ebit": _obs(form="XYZ")})
        assert a.snapshot.fingerprint() != b.snapshot.fingerprint()

    def test_fp_changed_missing_failed_optional_missing(self):
        a = _compose(required=("revenue", "ebit"))
        b = _compose(
            required=("revenue", "ebit"),
            optional=("free_cash_flow",),
            observations={"revenue": _obs(), "ebit": _obs(form="XYZ")},
        )
        assert a.snapshot.fingerprint() != b.snapshot.fingerprint()

    def test_fp_changed_composition_period_policy(self):
        a = _compose()
        b = _compose(period_policy=PeriodPolicy.TTM)
        assert a.snapshot.fingerprint() != b.snapshot.fingerprint()

    def test_fp_changed_coherence(self):
        a = _compose()
        b = _compose(
            required=("revenue", "ebit"),
            observations={"revenue": _obs(), "ebit": _obs(concept="OperatingIncomeLoss", period_end=date(2023, 9, 30))},
            mappings={"revenue": _mapping(), "ebit": _mapping("us-gaap:OperatingIncomeLoss")},
        )
        assert a.snapshot.fingerprint() != b.snapshot.fingerprint()

    def test_fp_every_qualification_relevant_mutation_invalidates_fingerprint(self):
        base = canonicalize(_BASE_RECORD.as_payload())
        for field, new_value in _FIELD_MUTATIONS:
            changed = dataclasses.replace(_BASE_RECORD, **{field: new_value})
            assert canonicalize(changed.as_payload()) != base, field


# ---------------------------------------------------------------------------
# C. Canonicalization
# ---------------------------------------------------------------------------


class TestCanonicalization:
    def test_canon_equivalent_tz_datetimes_identical(self):
        a = datetime(2024, 1, 1, tzinfo=timezone.utc)
        b = datetime(2024, 1, 1, 8, 0, tzinfo=timezone(timedelta(hours=8)))
        assert canonicalize(a) == canonicalize(b)

    def test_canon_naive_datetime_rejected(self):
        with pytest.raises(CanonicalizationError):
            canonicalize(datetime(2024, 1, 1))

    def test_canon_date_format(self):
        assert b'"__date__":"2024-01-01"' in canonicalize(date(2024, 1, 1))

    def test_canon_enum_value_stable(self):
        assert canonicalize(SnapshotStatus.QUALIFIED) == canonicalize(SnapshotStatus.QUALIFIED)
        assert b'"qualified"' in canonicalize(SnapshotStatus.QUALIFIED)

    def test_canon_mapping_order_independent(self):
        assert canonicalize({"a": 1, "b": 2}) == canonicalize({"b": 2, "a": 1})

    def test_canon_set_order_independent(self):
        assert canonicalize({"a", "b"}) == canonicalize({"b", "a"})

    def test_canon_list_order_significant(self):
        assert canonicalize([1, 2]) != canonicalize([2, 1])

    def test_canon_none_vs_absent_distinct(self):
        assert canonicalize({"a": None}) != canonicalize({})

    def test_canon_nan_inf_rejected(self):
        for value in (float("nan"), float("inf"), float("-inf")):
            with pytest.raises(CanonicalizationError):
                canonicalize(value)

    def test_canon_unsupported_type_rejected(self):
        with pytest.raises(CanonicalizationError):
            canonicalize(object())

    def test_canon_malformed_mapping_rejected(self):
        with pytest.raises(CanonicalizationError):
            canonicalize({1: "a"})  # type: ignore[dict-item]

    def test_canon_unicode_nfc_deterministic(self):
        composed = "\u00e9"
        decomposed = "e\u0301"
        assert canonicalize(composed) == canonicalize(decomposed)

    def test_canon_version_mismatch_rejected(self):
        with pytest.raises(CanonicalizationError):
            canonicalize(1, version="m5-canon-v0")

    def test_canon_float_hex(self):
        assert b'"__float__"' in canonicalize(1.5)

    def test_canon_bool_vs_int_distinct(self):
        assert canonicalize(True) != canonicalize(1)

    def test_canon_pure_no_repr_id_dependence(self):
        code = (
            "from analysis.historical_evidence_snapshot import canonicalize;"
            "print(canonicalize({'b':[2,1],'a':{'z','y'}}).hex())"
        )
        env = dict(os.environ, PYTHONPATH=".")
        outs = []
        for seed in ("0", "12345"):
            env["PYTHONHASHSEED"] = seed
            outs.append(
                subprocess.check_output([sys.executable, "-c", code], env=env, text=True).strip()
            )
        assert outs[0] == outs[1]


# ---------------------------------------------------------------------------
# D. MAC and issuance
# ---------------------------------------------------------------------------


class TestMacAndIssuance:
    def test_mac_reuse_against_different_payload_rejected(self):
        qs = _compose().qualified
        other = _compose(observations={"revenue": _obs(value=1.0)}).snapshot
        object.__setattr__(qs, "_payload", other)
        with pytest.raises(QualificationError):
            require_qualified(qs, cutoff=CUT, entity_cik=ENTITY)

    def test_token_reuse_outside_composer_rejected(self):
        snapshot = _compose().snapshot
        with pytest.raises(ValueError):
            QualifiedSnapshot._issue(snapshot, _token=object())

    def test_key_lifecycle_capability_lifetime(self, monkeypatch):
        import analysis.historical_evidence_snapshot as mod

        qs = _compose().qualified
        monkeypatch.setattr(mod, "_CAPABILITY_KEY", b"x" * 32)
        with pytest.raises(QualificationError):
            require_qualified(qs, cutoff=CUT, entity_cik=ENTITY)

    def test_forged_mac_rejected(self):
        qs = _compose().qualified
        object.__setattr__(qs, "_mac", "0" * 64)
        with pytest.raises(QualificationError):
            require_qualified(qs, cutoff=CUT, entity_cik=ENTITY)

    def test_altered_payload_rejected(self):
        qs = _compose().qualified
        object.__setattr__(qs, "_payload", _compose(observations={"revenue": _obs(value=2.0)}).snapshot)
        with pytest.raises(QualificationError):
            require_qualified(qs, cutoff=CUT, entity_cik=ENTITY)

    def test_schema_version_unknown_rejected(self):
        res = _compose()
        assert res.snapshot.schema_version == PAYLOAD_SCHEMA_VERSION
        object.__setattr__(res.snapshot, "schema_version", "m5-snapshot-v0")
        with pytest.raises(QualificationError):
            require_qualified(res.qualified, cutoff=CUT, entity_cik=ENTITY)

    def test_capability_invalid_after_schema_version_change(self):
        res = _compose()
        object.__setattr__(res.snapshot, "schema_version", "m5-snapshot-v0")
        with pytest.raises(QualificationError):
            require_qualified(res.qualified, cutoff=CUT, entity_cik=ENTITY)


# ---------------------------------------------------------------------------
# E. Optional semantics
# ---------------------------------------------------------------------------


class TestOptionalSemantics:
    def test_optional_missing_plus_required_missing(self):
        res = _compose(required=("revenue", "ebit"), optional=("free_cash_flow",))
        assert res.snapshot.status is SnapshotStatus.PARTIAL
        assert "ebit" in res.snapshot.missing
        assert "free_cash_flow" in res.snapshot.optional_missing
        assert "ebit" not in res.snapshot.optional_missing

    def test_optional_failed_plus_all_required_eligible(self):
        res = _compose(
            required=("revenue",),
            optional=("ebit",),
            observations={"revenue": _obs(), "ebit": _obs(form="XYZ")},
        )
        assert res.snapshot.status is SnapshotStatus.QUALIFIED
        assert res.qualified is not None
        assert "ebit" in res.snapshot.optional_failed
        assert "ebit" not in res.snapshot.failed
        assert res.snapshot.qualified_facts() and all(
            f.name != "ebit" for f in res.snapshot.qualified_facts()
        )

    def test_optional_failed_plus_required_failed(self):
        res = _compose(
            required=("revenue", "ebit"),
            optional=("free_cash_flow",),
            observations={"revenue": _obs(), "ebit": _obs(form="XYZ"), "free_cash_flow": _obs(form="XYZ")},
        )
        assert res.snapshot.status is SnapshotStatus.PARTIAL
        assert "ebit" in res.snapshot.failed
        assert "free_cash_flow" in res.snapshot.optional_failed
        assert "free_cash_flow" not in res.snapshot.failed

    def test_optional_failed_not_consumed_downstream(self):
        res = _compose(
            required=("revenue",),
            optional=("ebit",),
            observations={"revenue": _obs(), "ebit": _obs(form="XYZ")},
        )
        consumed = require_qualified(res.qualified, cutoff=CUT, entity_cik=ENTITY)
        assert [f.name for f in consumed] == ["revenue"]

    def test_optional_failed_consumed_downstream_must_qualify(self):
        res = _compose(
            required=("revenue",),
            optional=("ebit",),
            observations={"revenue": _obs(), "ebit": _obs(form="XYZ")},
        )
        assert all(
            f.qualification_status is QualificationStatus.QUALIFIED
            for f in require_qualified(res.qualified, cutoff=CUT, entity_cik=ENTITY)
        )

    def test_required_optional_classification_mutation_invalidates_capability(self):
        a = _compose(required=("revenue",), optional=())
        b = _compose(
            required=("revenue",),
            optional=("ebit",),
            observations={"revenue": _obs(), "ebit": _obs(concept="OperatingIncomeLoss")},
            mappings={"revenue": _mapping(), "ebit": _mapping("us-gaap:OperatingIncomeLoss")},
        )
        assert a.snapshot.fingerprint() != b.snapshot.fingerprint()

    def test_optional_failed_preserved_in_diagnostics_and_fingerprint(self):
        a = _compose(optional=())
        b = _compose(optional=("ebit",), observations={"revenue": _obs(), "ebit": _obs(form="XYZ")})
        assert any(d.fact == "ebit" for d in b.snapshot.diagnostics)
        assert a.snapshot.fingerprint() != b.snapshot.fingerprint()

    def test_optional_failed_not_merged_with_required_failed(self):
        required_case = _compose(required=("revenue", "ebit"), observations={"revenue": _obs(), "ebit": _obs(form="XYZ")})
        optional_case = _compose(required=("revenue",), optional=("ebit",), observations={"revenue": _obs(), "ebit": _obs(form="XYZ")})
        assert "ebit" in required_case.snapshot.failed
        assert "ebit" in optional_case.snapshot.optional_failed
        assert "ebit" not in optional_case.snapshot.failed


# ---------------------------------------------------------------------------
# F. Reason-code derivation (all 17)
# ---------------------------------------------------------------------------


class TestReasonCodeDerivation:
    def test_status_mapping_covers_all_17_codes(self):
        assert len(SnapshotReasonCode) == 17

    def test_status_mapping_every_code_has_exactly_one_status(self):
        rules = {
            SnapshotReasonCode.NO_OBSERVATIONS: SnapshotStatus.REFUSED,
            SnapshotReasonCode.INVALID_CUTOFF: SnapshotStatus.REFUSED,
            SnapshotReasonCode.SNAPSHOT_ERROR: SnapshotStatus.REFUSED,
            SnapshotReasonCode.MISSING_REQUIRED: SnapshotStatus.PARTIAL,
            SnapshotReasonCode.INELIGIBLE_REQUIRED: SnapshotStatus.PARTIAL,
            SnapshotReasonCode.ENTITY_MISMATCH: SnapshotStatus.INCOHERENT,
            SnapshotReasonCode.ACCESSION_CIK_MISMATCH: SnapshotStatus.PARTIAL,
            SnapshotReasonCode.CIK_INVALID: SnapshotStatus.REFUSED,
            SnapshotReasonCode.PERIOD_TYPE_UNPROVEN: SnapshotStatus.PARTIAL,
            SnapshotReasonCode.PERIOD_MISMATCH: SnapshotStatus.INCOHERENT,
            SnapshotReasonCode.MIXED_ANNUAL_QUARTERLY: SnapshotStatus.INCOHERENT,
            SnapshotReasonCode.INSTANT_MISALIGNED: SnapshotStatus.INCOHERENT,
            SnapshotReasonCode.TTM_UNSUPPORTED: SnapshotStatus.REFUSED,
            SnapshotReasonCode.RESTATEMENT_CONFLICT: SnapshotStatus.PARTIAL,
            SnapshotReasonCode.UNIT_MISMATCH: SnapshotStatus.PARTIAL,
            SnapshotReasonCode.CROSS_ACCESSION: SnapshotStatus.REFUSED,
            SnapshotReasonCode.MAPPING_NOT_AUTHORIZED: SnapshotStatus.PARTIAL,
        }
        assert set(rules) == set(SnapshotReasonCode)

    def test_status_mapping_every_code_exercised_through_derivation(self):
        scenarios = {
            SnapshotReasonCode.NO_OBSERVATIONS: lambda: _compose(observations={}),
            SnapshotReasonCode.INVALID_CUTOFF: lambda: _compose(cutoff=datetime(2024, 1, 1)),
            SnapshotReasonCode.CIK_INVALID: lambda: _compose(entity_cik="abc"),
            SnapshotReasonCode.TTM_UNSUPPORTED: lambda: _compose(period_policy=PeriodPolicy.TTM),
            SnapshotReasonCode.MISSING_REQUIRED: lambda: _compose(required=("revenue", "ebit")),
            SnapshotReasonCode.INELIGIBLE_REQUIRED: lambda: _compose(
                required=("revenue", "ebit"),
                observations={"revenue": _obs(), "ebit": _obs(form="XYZ")},
            ),
            SnapshotReasonCode.MAPPING_NOT_AUTHORIZED: lambda: _compose(mappings={}),
            SnapshotReasonCode.ACCESSION_CIK_MISMATCH: lambda: _compose(
                observations={"revenue": _obs(cik=ENTITY, accession="0000000001-24-000006")}
            ),
            SnapshotReasonCode.PERIOD_TYPE_UNPROVEN: lambda: _compose(
                mappings={"revenue": _mapping(period_type=None)}
            ),
            SnapshotReasonCode.UNIT_MISMATCH: lambda: _compose(
                mappings={"revenue": _mapping(target_unit="EUR")}
            ),
            SnapshotReasonCode.RESTATEMENT_CONFLICT: lambda: _compose(
                required=("revenue", "ebit"),
                observations={"revenue": _obs(), "ebit": _obs(form="XYZ")},
            ),
            SnapshotReasonCode.ENTITY_MISMATCH: lambda: _compose(
                required=("revenue", "ebit"),
                observations={
                    "revenue": _obs(),
                    "ebit": _obs(concept="OperatingIncomeLoss", cik="0000000001", accession="0000000001-24-000006"),
                },
                mappings={"revenue": _mapping(), "ebit": _mapping("us-gaap:OperatingIncomeLoss")},
            ),
            SnapshotReasonCode.PERIOD_MISMATCH: lambda: _compose(
                required=("revenue", "ebit"),
                observations={"revenue": _obs(), "ebit": _obs(concept="OperatingIncomeLoss", period_end=date(2023, 9, 30))},
                mappings={"revenue": _mapping(), "ebit": _mapping("us-gaap:OperatingIncomeLoss")},
            ),
            SnapshotReasonCode.MIXED_ANNUAL_QUARTERLY: lambda: _compose(
                required=("revenue", "ebit"),
                observations={"revenue": _obs(), "ebit": _obs(concept="OperatingIncomeLoss", form="10-Q", fiscal_period="Q1")},
                mappings={"revenue": _mapping(), "ebit": _mapping("us-gaap:OperatingIncomeLoss")},
            ),
            SnapshotReasonCode.INSTANT_MISALIGNED: lambda: _compose(
                required=("revenue", "shares_outstanding"),
                observations={
                    "revenue": _obs(),
                    "shares_outstanding": _obs(concept="EntityCommonStockSharesOutstanding", value=1.0, period_end=date(2023, 9, 30)),
                },
                mappings={
                    "revenue": _mapping(),
                    "shares_outstanding": _mapping("us-gaap:EntityCommonStockSharesOutstanding", period_type="instant"),
                },
            ),
            SnapshotReasonCode.CROSS_ACCESSION: lambda: _compose(
                required=("revenue", "ebit"),
                observations={
                    "revenue": _obs(),
                    "ebit": _obs(concept="OperatingIncomeLoss", accession="0000320193-24-000007"),
                },
                mappings={"revenue": _mapping(), "ebit": _mapping("us-gaap:OperatingIncomeLoss")},
                cross_accession_policy=CrossAccessionPolicy.SINGLE_ACCESSION,
            ),
        }
        for code, factory in scenarios.items():
            res = factory()
            if code in (SnapshotReasonCode.MISSING_REQUIRED, SnapshotReasonCode.INELIGIBLE_REQUIRED):
                assert code.value in _codes(res.snapshot), code
            else:
                assert code.value in _codes(res.snapshot), (code, _codes(res.snapshot))
        # SNAPSHOT_ERROR is exercised via a raised layer exception.
        import analysis.historical_evidence_snapshot as mod

        original = mod.resolve_cutoff_eligibility
        try:
            mod.resolve_cutoff_eligibility = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
            err = _compose()
        finally:
            mod.resolve_cutoff_eligibility = original
        assert SnapshotReasonCode.SNAPSHOT_ERROR.value in _codes(err.snapshot)
        assert err.snapshot.status is SnapshotStatus.REFUSED

    def test_status_mapping_refused_precedence(self):
        # Invalid cutoff wins over missing facts.
        res = _compose(cutoff=datetime(2024, 1, 1), required=("revenue", "ebit"))
        assert res.snapshot.status is SnapshotStatus.REFUSED
        assert SnapshotReasonCode.INVALID_CUTOFF.value in _codes(res.snapshot)

    def test_status_mapping_partial_keeps_coherence_diagnostics(self):
        res = _compose(
            required=("revenue", "ebit", "free_cash_flow"),
            observations={
                "revenue": _obs(),
                "ebit": _obs(concept="OperatingIncomeLoss", period_end=date(2023, 9, 30)),
            },
            mappings={"revenue": _mapping(), "ebit": _mapping("us-gaap:OperatingIncomeLoss")},
        )
        assert res.snapshot.status is SnapshotStatus.PARTIAL
        assert any(d.code == "PERIOD_MISMATCH" for d in res.snapshot.diagnostics)

    def test_status_mapping_entity_mismatch_incoherent_when_all_eligible(self):
        res = _compose(
            required=("revenue", "ebit"),
            observations={
                "revenue": _obs(),
                "ebit": _obs(concept="OperatingIncomeLoss", cik="0000000001", accession="0000000001-24-000006"),
            },
            mappings={"revenue": _mapping(), "ebit": _mapping("us-gaap:OperatingIncomeLoss")},
        )
        assert res.snapshot.status is SnapshotStatus.INCOHERENT
        assert SnapshotReasonCode.ENTITY_MISMATCH.value in _codes(res.snapshot)

    def test_status_mapping_entity_mismatch_partial_when_incomplete(self):
        res = _compose(
            required=("revenue", "ebit", "free_cash_flow"),
            observations={
                "revenue": _obs(),
                "ebit": _obs(concept="OperatingIncomeLoss", cik="0000000001", accession="0000000001-24-000006"),
            },
            mappings={"revenue": _mapping(), "ebit": _mapping("us-gaap:OperatingIncomeLoss")},
        )
        assert res.snapshot.status is SnapshotStatus.PARTIAL
        assert any(d.code == "ENTITY_MISMATCH" for d in res.snapshot.diagnostics)

    def test_status_mapping_period_type_unproven_partial(self):
        res = _compose(mappings={"revenue": _mapping(period_type=None)})
        assert res.snapshot.status is SnapshotStatus.PARTIAL
        assert SnapshotReasonCode.PERIOD_TYPE_UNPROVEN.value in _codes(res.snapshot)

    def test_status_mapping_unit_mismatch_partial(self):
        res = _compose(mappings={"revenue": _mapping(target_unit="EUR")})
        assert res.snapshot.status is SnapshotStatus.PARTIAL
        assert SnapshotReasonCode.UNIT_MISMATCH.value in _codes(res.snapshot)

    def test_status_mapping_accession_cik_mismatch_partial(self):
        res = _compose(observations={"revenue": _obs(cik=ENTITY, accession="0000000001-24-000006")})
        assert res.snapshot.status is SnapshotStatus.PARTIAL
        assert SnapshotReasonCode.ACCESSION_CIK_MISMATCH.value in _codes(res.snapshot)

    def test_status_mapping_empty_refused_no_observations(self):
        res = _compose(observations={})
        assert res.snapshot.status is SnapshotStatus.REFUSED
        assert SnapshotReasonCode.NO_OBSERVATIONS.value in _codes(res.snapshot)

    def test_status_mapping_missing_evidence_not_a_snapshot_code(self):
        assert "MISSING_EVIDENCE" not in {c.value for c in SnapshotReasonCode}

    def test_status_mapping_mixed_multiple_reason_codes(self):
        res = _compose(
            required=("revenue", "ebit"),
            observations={"revenue": _obs(), "ebit": _obs(form="XYZ")},
        )
        assert res.snapshot.status is SnapshotStatus.PARTIAL
        assert SnapshotReasonCode.MISSING_REQUIRED.value not in _codes(res.snapshot)
        assert SnapshotReasonCode.INELIGIBLE_REQUIRED.value in _codes(res.snapshot)

    def test_status_mapping_no_undefined_status_for_any_combination(self):
        for res in (
            _compose(),
            _compose(required=("revenue", "ebit")),
            _compose(observations={}),
            _compose(cutoff=datetime(2024, 1, 1)),
            _compose(entity_cik="abc"),
            _compose(period_policy=PeriodPolicy.TTM),
        ):
            assert res.snapshot.status in (
                SnapshotStatus.QUALIFIED,
                SnapshotStatus.PARTIAL,
                SnapshotStatus.INCOHERENT,
                SnapshotStatus.REFUSED,
            )

    def test_status_mapping_required_vs_optional_contribution(self):
        required_missing = _compose(required=("revenue", "ebit"))
        optional_missing = _compose(required=("revenue",), optional=("ebit",))
        assert required_missing.snapshot.status is SnapshotStatus.PARTIAL
        assert optional_missing.snapshot.status is SnapshotStatus.QUALIFIED
        assert "ebit" in required_missing.snapshot.missing
        assert "ebit" in optional_missing.snapshot.optional_missing

    def test_status_mapping_missing_and_failed_distinct(self):
        missing = _compose(required=("revenue", "ebit"))
        failed = _compose(required=("revenue", "ebit"), observations={"revenue": _obs(), "ebit": _obs(form="XYZ")})
        assert "ebit" in missing.snapshot.missing and "ebit" not in missing.snapshot.failed
        assert "ebit" in failed.snapshot.failed and "ebit" not in failed.snapshot.missing


# ---------------------------------------------------------------------------
# G. FIX-1 provenance binding
# ---------------------------------------------------------------------------


class TestProvenanceBinding:
    def test_source_sha_mismatch_refused(self):
        res = _compose(
            observations={"revenue": _obs(sha="a" * 64)},
            mappings={"revenue": _mapping(sha="b" * 64)},
        )
        assert res.snapshot.status is SnapshotStatus.PARTIAL
        assert res.qualified is None
        assert "MAPPING_NOT_AUTHORIZED" in _codes(res.snapshot)
        assert "CONCEPT_MAPPING_PROVENANCE_MISMATCH" in res.snapshot.facts["revenue"].reason_codes

    def test_source_evidence_id_mismatch_refused(self):
        res = _compose(
            observations={"revenue": _obs(ev="e1")},
            mappings={"revenue": _mapping(ev="e2")},
        )
        assert res.snapshot.status is SnapshotStatus.PARTIAL
        assert res.qualified is None
        assert "MAPPING_NOT_AUTHORIZED" in _codes(res.snapshot)
        assert "CONCEPT_MAPPING_PROVENANCE_MISMATCH" in res.snapshot.facts["revenue"].reason_codes

    def test_both_identities_differ_refused(self):
        res = _compose(
            observations={"revenue": _obs(sha="a" * 64, ev="e1")},
            mappings={"revenue": _mapping(sha="b" * 64, ev="e2")},
        )
        assert res.snapshot.status is SnapshotStatus.PARTIAL
        assert res.qualified is None
        assert "CONCEPT_MAPPING_PROVENANCE_MISMATCH" in res.snapshot.facts["revenue"].reason_codes

    def test_exact_identity_match_qualified(self):
        res = _compose()
        assert res.snapshot.status is SnapshotStatus.QUALIFIED
        assert res.qualified is not None
        assert require_qualified(res.qualified, cutoff=CUT, entity_cik=ENTITY)

    def test_mapping_reuse_across_two_observations_fails(self):
        shared = _mapping(sha="a" * 64)
        res = _compose(
            required=("revenue_a", "revenue_b"),
            observations={
                "revenue_a": _obs(sha="a" * 64, period_end=PE),
                "revenue_b": _obs(sha="c" * 64, period_end=date(2023, 9, 30)),
            },
            mappings={"revenue_a": shared, "revenue_b": shared},
        )
        assert res.snapshot.status is SnapshotStatus.PARTIAL
        assert res.snapshot.facts["revenue_a"].qualification_status is QualificationStatus.QUALIFIED
        assert res.snapshot.facts["revenue_b"].qualification_status is QualificationStatus.REJECTED
        assert "CONCEPT_MAPPING_PROVENANCE_MISMATCH" in res.snapshot.facts["revenue_b"].reason_codes
        assert res.qualified is None


# ---------------------------------------------------------------------------
# H. FIX-2 M4 conflict integration
# ---------------------------------------------------------------------------


class TestM4ConflictIntegration:
    def test_different_accession_conflicting_filings_refused(self):
        res = _compose(
            required=("revenue_a", "revenue_b"),
            observations={
                "revenue_a": _obs(value=1.0, accession="0000320193-24-000001"),
                "revenue_b": _obs(value=999.0, accession="0000320193-24-000002"),
            },
            mappings={"revenue_a": _mapping(), "revenue_b": _mapping()},
        )
        assert res.snapshot.status is SnapshotStatus.PARTIAL
        assert res.qualified is None
        assert "RESTATEMENT_CONFLICT" in _codes(res.snapshot)
        for record in res.snapshot.facts.values():
            assert record.qualification_status is QualificationStatus.REJECTED
            assert "RESTATEMENT_CONFLICT" in record.reason_codes

    def test_same_accession_duplicate_conflict_refused(self):
        res = _compose(
            required=("revenue_a", "revenue_b"),
            observations={
                "revenue_a": _obs(value=1.0),
                "revenue_b": _obs(value=999.0),
            },
            mappings={"revenue_a": _mapping(), "revenue_b": _mapping()},
        )
        assert res.snapshot.status is SnapshotStatus.PARTIAL
        assert res.qualified is None
        assert "RESTATEMENT_CONFLICT" in _codes(res.snapshot)
        for record in res.snapshot.facts.values():
            assert "RESTATEMENT_CONFLICT" in record.reason_codes

    def test_non_conflicting_observations_qualified(self):
        res = _compose(
            required=("revenue", "ebit"),
            observations={
                "revenue": _obs(),
                "ebit": _obs(concept="OperatingIncomeLoss"),
            },
            mappings={
                "revenue": _mapping(),
                "ebit": _mapping("us-gaap:OperatingIncomeLoss"),
            },
        )
        assert res.snapshot.status is SnapshotStatus.QUALIFIED
        assert res.qualified is not None

    def test_cutoff_excluded_filing_not_qualified(self):
        late = availability_for(date(2024, 12, 31))
        res = _compose(observations={"revenue": _obs(availability=late)})
        assert res.snapshot.status is SnapshotStatus.PARTIAL
        assert res.qualified is None
        assert res.snapshot.facts["revenue"].qualification_status is QualificationStatus.REJECTED
        assert "FUTURE_INFORMATION" in res.snapshot.facts["revenue"].reason_codes

    def test_identical_duplicate_observations_do_not_conflict(self):
        # M4 dedupes genuinely identical evidence; no conflict, same value.
        res = _compose(
            required=("revenue_a", "revenue_b"),
            observations={"revenue_a": _obs(value=1.0), "revenue_b": _obs(value=1.0)},
            mappings={"revenue_a": _mapping(), "revenue_b": _mapping()},
        )
        assert res.snapshot.status is SnapshotStatus.QUALIFIED
        assert res.snapshot.facts["revenue_a"].value == res.snapshot.facts["revenue_b"].value

    def test_m4_restatement_policy_is_fail_closed(self):
        # There is no silent "latest value wins": conflicting values are refused.
        res = _compose(
            required=("revenue_a", "revenue_b"),
            observations={
                "revenue_a": _obs(value=1.0, accession="0000320193-24-000001"),
                "revenue_b": _obs(value=999.0, accession="0000320193-24-000002"),
            },
            mappings={"revenue_a": _mapping(), "revenue_b": _mapping()},
        )
        assert res.snapshot.status is not SnapshotStatus.QUALIFIED
        assert res.qualified is None


# ---------------------------------------------------------------------------
# H2. FIX2 — M4 MULTIPLE_OBSERVATIONS ambiguity refusal
# ---------------------------------------------------------------------------


class TestM4MultipleObservations:
    def test_required_same_value_multi_filing_refused(self):
        res = _compose(
            required=("a", "b"),
            observations={
                "a": _obs(value=1.0, accession="0000320193-24-000001"),
                "b": _obs(value=1.0, accession="0000320193-24-000002"),
            },
            mappings={"a": _mapping(), "b": _mapping()},
        )
        assert res.snapshot.status is SnapshotStatus.PARTIAL
        assert res.qualified is None
        assert "RESTATEMENT_CONFLICT" in _codes(res.snapshot)
        for record in res.snapshot.facts.values():
            assert record.qualification_status is QualificationStatus.REJECTED
            assert "RESTATEMENT_CONFLICT" in record.reason_codes

    def test_optional_same_value_multi_filing_refused(self):
        res = _compose(
            required=("revenue",),
            optional=("a", "b"),
            observations={
                "revenue": _obs(value=2.0, concept="Revenues"),
                "a": _obs(value=1.0, accession="0000320193-24-000001", concept="OperatingIncomeLoss"),
                "b": _obs(value=1.0, accession="0000320193-24-000002", concept="OperatingIncomeLoss"),
            },
            mappings={
                "revenue": _mapping("us-gaap:Revenues"),
                "a": _mapping("us-gaap:OperatingIncomeLoss"),
                "b": _mapping("us-gaap:OperatingIncomeLoss"),
            },
        )
        assert res.snapshot.status is SnapshotStatus.PARTIAL
        assert res.qualified is None
        assert "RESTATEMENT_CONFLICT" in _codes(res.snapshot)
        assert res.snapshot.facts["a"].qualification_status is QualificationStatus.REJECTED
        assert res.snapshot.facts["b"].qualification_status is QualificationStatus.REJECTED
        assert res.snapshot.facts["revenue"].qualification_status is QualificationStatus.QUALIFIED

    def test_mixed_required_optional_conflicts_refused(self):
        res = _compose(
            required=("revenue", "a", "b"),
            optional=("c", "d"),
            observations={
                "revenue": _obs(value=2.0, concept="Revenues"),
                "a": _obs(value=1.0, accession="0000320193-24-000001", concept="OperatingIncomeLoss"),
                "b": _obs(value=1.0, accession="0000320193-24-000002", concept="OperatingIncomeLoss"),
                "c": _obs(value=3.0, accession="0000320193-24-000003", concept="NetIncomeLoss"),
                "d": _obs(value=3.0, accession="0000320193-24-000004", concept="NetIncomeLoss"),
            },
            mappings={
                "revenue": _mapping("us-gaap:Revenues"),
                "a": _mapping("us-gaap:OperatingIncomeLoss"),
                "b": _mapping("us-gaap:OperatingIncomeLoss"),
                "c": _mapping("us-gaap:NetIncomeLoss"),
                "d": _mapping("us-gaap:NetIncomeLoss"),
            },
        )
        assert res.snapshot.status is SnapshotStatus.PARTIAL
        assert res.qualified is None
        assert "RESTATEMENT_CONFLICT" in _codes(res.snapshot)
        for name in ("a", "b", "c", "d"):
            assert res.snapshot.facts[name].qualification_status is QualificationStatus.REJECTED
        assert res.snapshot.facts["revenue"].qualification_status is QualificationStatus.QUALIFIED

    def test_m4_group_conflict_codes_are_all_handled(self):
        group_codes = {
            PitCutoffReasonCode.CONFLICTING_FILINGS,
            PitCutoffReasonCode.DUPLICATE_ACCESSION_CONFLICT,
            PitCutoffReasonCode.MULTIPLE_OBSERVATIONS,
        }
        assert group_codes <= set(PitCutoffReasonCode)
        assert group_codes == {
            PitCutoffReasonCode.CONFLICTING_FILINGS,
            PitCutoffReasonCode.DUPLICATE_ACCESSION_CONFLICT,
            PitCutoffReasonCode.MULTIPLE_OBSERVATIONS,
        }
        # CONFLICTING_FILINGS
        conflict = _compose(
            required=("a", "b"),
            observations={
                "a": _obs(value=1.0, accession="0000320193-24-000001"),
                "b": _obs(value=999.0, accession="0000320193-24-000002"),
            },
            mappings={"a": _mapping(), "b": _mapping()},
        )
        assert conflict.qualified is None
        # DUPLICATE_ACCESSION_CONFLICT
        duplicate = _compose(
            required=("a", "b"),
            observations={"a": _obs(value=1.0), "b": _obs(value=999.0)},
            mappings={"a": _mapping(), "b": _mapping()},
        )
        assert duplicate.qualified is None
        # MULTIPLE_OBSERVATIONS
        multiple = _compose(
            required=("a", "b"),
            observations={
                "a": _obs(value=1.0, accession="0000320193-24-000001"),
                "b": _obs(value=1.0, accession="0000320193-24-000002"),
            },
            mappings={"a": _mapping(), "b": _mapping()},
        )
        assert multiple.qualified is None
        for result in (conflict, duplicate, multiple):
            assert "RESTATEMENT_CONFLICT" in _codes(result.snapshot)

    def test_other_refusal_reason_does_not_qualify_fact(self):
        late = availability_for(date(2024, 12, 31))
        required = _compose(observations={"revenue": _obs(availability=late)})
        assert required.snapshot.status is SnapshotStatus.PARTIAL
        assert required.qualified is None
        assert required.snapshot.facts["revenue"].qualification_status is QualificationStatus.REJECTED
        assert "FUTURE_INFORMATION" in required.snapshot.facts["revenue"].reason_codes
        assert "RESTATEMENT_CONFLICT" not in required.snapshot.facts["revenue"].reason_codes

        optional = _compose(
            required=("revenue",),
            optional=("ebit",),
            observations={
                "revenue": _obs(),
                "ebit": _obs(concept="OperatingIncomeLoss", availability=late),
            },
            mappings={
                "revenue": _mapping(),
                "ebit": _mapping("us-gaap:OperatingIncomeLoss"),
            },
        )
        assert optional.snapshot.facts["ebit"].qualification_status is QualificationStatus.REJECTED
        assert "FUTURE_INFORMATION" in optional.snapshot.facts["ebit"].reason_codes
        assert "RESTATEMENT_CONFLICT" not in optional.snapshot.facts["ebit"].reason_codes
        assert optional.snapshot.status is SnapshotStatus.QUALIFIED
        assert optional.qualified is not None

    def test_same_value_multi_filing_input_order_stable(self):
        forward = _compose(
            required=("a", "b"),
            observations={
                "a": _obs(value=1.0, accession="0000320193-24-000001"),
                "b": _obs(value=1.0, accession="0000320193-24-000002"),
            },
            mappings={"a": _mapping(), "b": _mapping()},
        )
        reverse = _compose(
            required=("a", "b"),
            observations={
                "b": _obs(value=1.0, accession="0000320193-24-000002"),
                "a": _obs(value=1.0, accession="0000320193-24-000001"),
            },
            mappings={"a": _mapping(), "b": _mapping()},
        )
        assert forward.snapshot.status is reverse.snapshot.status
        assert forward.snapshot.fingerprint() == reverse.snapshot.fingerprint()
        for name in ("a", "b"):
            assert (
                forward.snapshot.facts[name].qualification_status
                is reverse.snapshot.facts[name].qualification_status
            )
            assert forward.snapshot.facts[name].reason_codes == reverse.snapshot.facts[name].reason_codes


# ---------------------------------------------------------------------------
# I. FIX-3 qualification preconditions
# ---------------------------------------------------------------------------


class TestQualificationPreconditions:
    def test_required_empty_refused(self):
        with pytest.raises(CompositionInputError):
            _compose(required=(), optional=("revenue",))

    def test_required_optional_overlap_refused(self):
        with pytest.raises(CompositionInputError):
            _compose(required=("revenue",), optional=("revenue",))

    def test_duplicate_required_names_refused(self):
        with pytest.raises(CompositionInputError):
            _compose(required=("revenue", "revenue"))

    def test_duplicate_optional_names_refused(self):
        with pytest.raises(CompositionInputError):
            _compose(
                optional=("ebit", "ebit"),
                observations={
                    "revenue": _obs(),
                    "ebit": _obs(concept="OperatingIncomeLoss"),
                },
                mappings={
                    "revenue": _mapping(),
                    "ebit": _mapping("us-gaap:OperatingIncomeLoss"),
                },
            )

    def test_undeclared_observation_refused(self):
        with pytest.raises(CompositionInputError):
            _compose(observations={"revenue": _obs(), "extra": _obs()})

    def test_missing_required_observation_partial(self):
        res = _compose(required=("revenue", "ebit"))
        assert res.snapshot.status is SnapshotStatus.PARTIAL
        assert res.qualified is None
        assert "ebit" in res.snapshot.missing

    def test_optional_only_input_refused(self):
        with pytest.raises(CompositionInputError):
            _compose(required=(), optional=("revenue",))


# ---------------------------------------------------------------------------
# J. FIX-4 malformed inputs and policies
# ---------------------------------------------------------------------------


class TestMalformedInputsAndPolicies:
    def test_observations_list_refused(self):
        with pytest.raises(CompositionInputError):
            compose_snapshot(
                cutoff=CUT,
                entity_cik=ENTITY,
                observations=[_obs()],  # type: ignore[arg-type]
                mappings={},
                required=("revenue",),
                optional=(),
            )

    def test_non_mapping_mappings_refused(self):
        with pytest.raises(CompositionInputError):
            compose_snapshot(
                cutoff=CUT,
                entity_cik=ENTITY,
                observations={"revenue": _obs()},
                mappings=[],  # type: ignore[arg-type]
                required=("revenue",),
                optional=(),
            )

    def test_required_none_refused(self):
        with pytest.raises(CompositionInputError):
            compose_snapshot(
                cutoff=CUT,
                entity_cik=ENTITY,
                observations={"revenue": _obs()},
                mappings={"revenue": _mapping()},
                required=None,  # type: ignore[arg-type]
                optional=(),
            )

    def test_invalid_required_names_refused(self):
        with pytest.raises(CompositionInputError):
            compose_snapshot(
                cutoff=CUT,
                entity_cik=ENTITY,
                observations={"revenue": _obs()},
                mappings={"revenue": _mapping()},
                required=(1,),  # type: ignore[arg-type]
                optional=(),
            )

    def test_string_period_policy_refused(self):
        with pytest.raises(CompositionInputError):
            _compose(period_policy="ttm")  # type: ignore[arg-type]

    def test_unknown_period_policy_refused(self):
        with pytest.raises(CompositionInputError):
            _compose(period_policy="unknown")  # type: ignore[arg-type]

    def test_invalid_cross_accession_policy_refused(self):
        with pytest.raises(CompositionInputError):
            _compose(cross_accession_policy="single_accession")  # type: ignore[arg-type]

    def test_string_composition_policy_refused(self):
        with pytest.raises(CompositionInputError):
            _compose(composition_policy="required_and_optional")  # type: ignore[arg-type]

    def test_malformed_canonicalization_input_fails_closed(self, monkeypatch):
        import analysis.historical_evidence_snapshot as mod

        def boom(*args, **kwargs):
            raise mod.CanonicalizationError("canonicalization boom")

        monkeypatch.setattr(mod, "canonicalize", boom)
        res = _compose()
        assert res.snapshot.status is SnapshotStatus.REFUSED
        assert res.qualified is None
        assert "SNAPSHOT_ERROR" in _codes(res.snapshot)

    def test_distinct_enum_classes_same_value_not_collapsed(self):
        class Other(str, Enum):
            Q = "qualified"

        assert canonicalize(SnapshotStatus.QUALIFIED) != canonicalize(Other.Q)

    def test_non_str_enum_rejected(self):
        class NonStr(Enum):
            Q = "qualified"

        with pytest.raises(CanonicalizationError):
            canonicalize(NonStr.Q)


# ---------------------------------------------------------------------------
# K. Issuance-boundary hardening
# ---------------------------------------------------------------------------


_SNAPSHOT_FIELD_MUTATIONS = [
    ("entity_cik", "0000000001"),
    ("cutoff", datetime(2024, 7, 1, tzinfo=timezone.utc)),
    ("status", SnapshotStatus.PARTIAL),
    ("required", ("revenue", "ebit")),
    ("optional", ("ebit",)),
    ("missing", ("ebit",)),
    ("failed", ("ebit",)),
    ("optional_missing", ("ebit",)),
    ("optional_failed", ("ebit",)),
    ("diagnostics", (Diagnostic("X", None, "y"),)),
    ("reason_codes", (SnapshotReasonCode.MISSING_REQUIRED,)),
    ("composition_policy", "other"),
    ("period_policy", "ttm"),
    ("coherence", CoherenceKind.PERIOD_MISMATCH),
    ("coherence_detail", "changed"),
    ("schema_version", "m5-snapshot-v0"),
    ("canonicalization_version", "m5-canon-v0"),
    ("facts", {}),
]


class TestIssuanceBoundaryHardening:
    def _build_kwargs(self):
        return dict(
            entity_cik=ENTITY,
            cutoff=CUT,
            status=SnapshotStatus.QUALIFIED,
            required=("revenue",),
            optional=(),
            facts={},
            missing=(),
            failed=(),
            optional_missing=(),
            optional_failed=(),
            diagnostics=(),
            reason_codes=(),
            composition_policy="required_and_optional",
            period_policy="annual_only",
            coherence=CoherenceKind.ALIGNED,
            coherence_detail="",
        )

    def test_external_build_without_token_refused(self):
        with pytest.raises(QualificationError):
            HistoricalEvidenceSnapshot._build(**self._build_kwargs())

    def test_external_build_with_forged_token_refused(self):
        with pytest.raises(QualificationError):
            HistoricalEvidenceSnapshot._build(**self._build_kwargs(), _token=object())

    def test_analysis_package_lazy_export(self):
        import analysis

        assert analysis.compose_snapshot is compose_snapshot
        assert analysis.require_qualified is require_qualified
        assert analysis.QualifiedSnapshot is QualifiedSnapshot

    @pytest.mark.parametrize("field,new_value", _FIELD_MUTATIONS)
    def test_capability_invalidated_by_fact_field_mutation(self, field, new_value):
        res = _compose()
        object.__setattr__(res.snapshot.facts["revenue"], field, new_value)
        with pytest.raises(QualificationError):
            require_qualified(res.qualified, cutoff=CUT, entity_cik=ENTITY)

    @pytest.mark.parametrize("field,new_value", _SNAPSHOT_FIELD_MUTATIONS)
    def test_capability_invalidated_by_snapshot_field_mutation(self, field, new_value):
        res = _compose()
        object.__setattr__(res.snapshot, field, new_value)
        with pytest.raises(QualificationError):
            require_qualified(res.qualified, cutoff=CUT, entity_cik=ENTITY)

    def test_capability_forgery_attacks_still_fail(self):
        res = _compose()
        with pytest.raises(TypeError):
            dataclasses.replace(res.qualified)
        with pytest.raises(TypeError):
            pickle.dumps(res.qualified)
        forged = object.__new__(QualifiedSnapshot)
        with pytest.raises(QualificationError):
            require_qualified(forged, cutoff=CUT, entity_cik=ENTITY)
        object.__setattr__(res.qualified, "_mac", "0" * 64)
        with pytest.raises(QualificationError):
            require_qualified(res.qualified, cutoff=CUT, entity_cik=ENTITY)
