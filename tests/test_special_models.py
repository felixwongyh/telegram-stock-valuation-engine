from classification.classifier import BusinessClassifier
from data import DataValidator, FinancialNormalizer, SyntheticDataProvider
from models.router import ModelRouter


class TestSpecialModels:
    def test_reit_nav_model_runs(self):
        d = SyntheticDataProvider().get_financial_data("PLD")
        d = FinancialNormalizer.normalize_all(d)
        d = DataValidator.validate(d)
        p = BusinessClassifier().classify(d)
        assert "REIT NAV" in p.applicable_models
        r = ModelRouter().run_single(d, p, "REIT NAV")
        assert r is not None
        assert r.is_success()
        assert r.value_per_share is not None
        assert r.value_per_share > 0

    def test_bank_ddm_model_runs(self):
        d = SyntheticDataProvider().get_financial_data("JPM")
        d = FinancialNormalizer.normalize_all(d)
        d = DataValidator.validate(d)
        p = BusinessClassifier().classify(d)
        assert "Bank DDM" in p.applicable_models
        r = ModelRouter().run_single(d, p, "Bank DDM")
        assert r is not None
        assert r.is_success()
        assert r.value_per_share is not None
        assert r.value_per_share > 0

    def test_sotp_model_runs(self, synthetic_source_verifier, sotp_with_verifier):
        d = SyntheticDataProvider().get_financial_data("AAPL")
        d = FinancialNormalizer.normalize_all(d)
        d = DataValidator.validate(d)
        from data.models import CompanyProfile

        profile = CompanyProfile(
            ticker="TEST",
            business_type="Conglomerate",
            classification_confidence=0.9,
            classification_reasons=["synthetic conglomerate"],
            applicable_models=["SOTP"],
            not_applicable_models=[],
            not_applicable_reasons={},
            revenue_characteristic="Large Cap",
            growth_profile="Moderate Growth",
            profitability_profile="Excellent",
            cash_flow_profile="Strong FCF",
            leverage_profile="Low Leverage",
            capital_intensity="Capital Intensive",
            is_financial_institution=False,
            is_reit=False,
        )
        # ---- No independent segment data ⇒ circular ⇒ display-only (P1-SOTP) --
        # The parts are just ML exposures (or a single operating block) scaled by
        # the company's OWN EV/Revenue, so the result carries no independent
        # information. It is still computed for display, but must NOT count as a
        # solved valuation.
        from models.sotp import SOTPModel, SOTP_INSUFFICIENT

        r = ModelRouter().run_single(d, profile, "SOTP")
        assert r is not None
        assert r.value_per_share is not None
        assert r.value_per_share > 0
        assert not r.is_success()
        assert r.breakdown["sotp_state"] == SOTP_INSUFFICIENT
        assert r.breakdown["display_only"] is True
        # Every business segment must be non-independent (circular).
        assert r.breakdown["n_independent_segments"] == 0

        # ---- Independent external segments ⇒ evidenced but diagnostic -------
        # Supplying segments is not by itself evidence, and a well-formed
        # citation is not a verified filing. This test proves the contract
        # *admits* genuinely verified input, so it injects the synthetic test
        # resolver from conftest (fabricated accession, not a real filing).
        #
        # T12: revenue and EV are evidenced (all_validated), but the applied
        # multiples have no independent evidence — no source in this repository
        # can attest a comparable-company multiple. The set is therefore
        # APPROXIMATE / display-only, not SOLVED.
        from tests.conftest import SYNTHETIC_SOTP_ACCESSION, SyntheticSourceVerifier

        r_ok = sotp_with_verifier(
            SyntheticSourceVerifier(
                values={"energy": 1.0e10, "utilities": 5.0e9}
            )
        ).run(
            d, profile,
            segments=[
                {"label": "Energy", "segment_ev": 5.0e10, "revenue": 1.0e10,
                 "applied_multiple": 5.0, "multiple_basis": "EV/EBITDA",
                 "source": f"SEC: {SYNTHETIC_SOTP_ACCESSION}", "as_of": "2025-09-30",
                 "activity": "Upstream oil and gas production"},
                {"label": "Utilities", "segment_ev": 3.0e10, "revenue": 5.0e9,
                 "applied_multiple": 6.0, "multiple_basis": "EV/EBITDA",
                 "source": f"SEC: {SYNTHETIC_SOTP_ACCESSION}", "as_of": "2025-09-30",
                 "activity": "Regulated electric utility distribution"},
            ],
        )
        assert r_ok.breakdown["segment_provenance"]["all_validated"] is True
        assert r_ok.breakdown["sotp_state"] == "APPROXIMATE"
        assert r_ok.breakdown["n_independent_segments"] == 2
        assert r_ok.breakdown["display_only"] is True
        assert r_ok.breakdown["multiple_evidence_verified"] is False
        assert (r_ok.comparability or {}).get("peer_valid") is False
