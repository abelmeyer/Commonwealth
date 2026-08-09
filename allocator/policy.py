"""The allocation policy: every knob, in one loggable object (SPEC §11).

An allocation run is reproducible only if the parameters that produced it are
recoverable. Scattering them across keyword arguments at the call site means a
weight vector in the Ledger with no way to reconstruct why. One immutable,
validated policy object travels with the result instead.

Defaults are the SPEC §11 defaults, and the shipped default is deliberately
the most inert configuration that still does the job: risk parity, Ledoit-Wolf
shrinkage on, neutral (empty) regime tilts, and the drawdown ladder active.
"""
from __future__ import annotations

import math
from typing import Dict, Mapping, Optional

from allocator.cvar import DEFAULT_CVAR_ALPHA
from allocator.errors import PolicyError
from allocator.regime import HysteresisPolicy, RegimeTiltTable
from allocator.rotation import RotationTable
from allocator.scaling import ScalingPolicy

#: The risk-parity baseline (SPEC §11). No expected-return forecast.
METHOD_RISK_PARITY = "risk_parity"
#: The Phase 7 / D-029 scenario-based mean-CVaR variant. Requires cvxpy.
METHOD_MEAN_CVAR = "mean_cvar"
#: The mean-variance arm of the counterfactual. Requires cvxpy.
METHOD_MEAN_VARIANCE = "mean_variance"

METHODS = (METHOD_RISK_PARITY, METHOD_MEAN_CVAR, METHOD_MEAN_VARIANCE)


class AllocationPolicy:
    """Immutable configuration for one allocation run."""

    __slots__ = (
        "method",
        "scaling",
        "hysteresis",
        "tilt_table",
        "rotation_table",
        "pod_families",
        "shrink_covariance",
        "cvar_alpha",
        "risk_aversion",
        "target_return",
        "max_pod_weight",
        "apply_ladder",
    )

    def __init__(
        self,
        method: str = METHOD_RISK_PARITY,
        scaling: "Optional[ScalingPolicy]" = None,
        hysteresis: "Optional[HysteresisPolicy]" = None,
        tilt_table: "Optional[RegimeTiltTable]" = None,
        rotation_table: "Optional[RotationTable]" = None,
        pod_families: "Optional[Mapping[str, str]]" = None,
        shrink_covariance: bool = True,
        cvar_alpha: float = DEFAULT_CVAR_ALPHA,
        risk_aversion: "Optional[float]" = 1.0,
        target_return: "Optional[float]" = None,
        max_pod_weight: "Optional[float]" = None,
        apply_ladder: bool = True,
    ) -> None:
        if method not in METHODS:
            raise PolicyError(f"unknown method {method!r}; choose one of {METHODS}")
        active_scaling = ScalingPolicy() if scaling is None else scaling
        if type(active_scaling) is not ScalingPolicy:
            raise PolicyError(f"scaling must be a ScalingPolicy, got {type(active_scaling).__name__}")
        active_hysteresis = HysteresisPolicy() if hysteresis is None else hysteresis
        if type(active_hysteresis) is not HysteresisPolicy:
            raise PolicyError(
                f"hysteresis must be a HysteresisPolicy, got {type(active_hysteresis).__name__}"
            )
        active_table = RegimeTiltTable.neutral() if tilt_table is None else tilt_table
        if type(active_table) is not RegimeTiltTable:
            raise PolicyError(f"tilt_table must be a RegimeTiltTable, got {type(active_table).__name__}")

        # The RULES §5 rotation table (gross + family tilts) and the pod-keyed
        # tilt table are two representations of the same stage; running both
        # would tilt the book twice for one regime reading.
        active_families: "Optional[Dict[str, str]]" = None
        if rotation_table is not None:
            if type(rotation_table) is not RotationTable:
                raise PolicyError(
                    f"rotation_table must be a RotationTable, got {type(rotation_table).__name__}"
                )
            if not active_table.is_neutral:
                raise PolicyError(
                    "rotation_table and a non-neutral tilt_table cannot both apply; "
                    "one regime reading must tilt the book exactly once"
                )
            if pod_families is None:
                raise PolicyError(
                    "a rotation_table requires pod_families (pod id -> manifest family, "
                    "SPEC §7): the RULES §5 tilts are family-keyed, and a pod without a "
                    "declared family would be silently exempt from a cut aimed at it"
                )
            active_families = {}
            for pod, family in dict(pod_families).items():
                if not isinstance(pod, str) or not pod.strip():
                    raise PolicyError(f"pod ids in pod_families must be non-empty strings, got {pod!r}")
                if not isinstance(family, str) or not family.strip():
                    raise PolicyError(
                        f"pod {pod!r} declares an invalid family {family!r}; families are "
                        "non-empty strings from the tribute manifest (SPEC §7)"
                    )
                active_families[pod.strip()] = family.strip()
        elif pod_families is not None:
            raise PolicyError(
                "pod_families is only meaningful alongside a rotation_table; passing it "
                "alone is almost certainly a mis-wired policy"
            )

        alpha = float(cvar_alpha)
        if not math.isfinite(alpha) or not 0.0 < alpha < 1.0:
            raise PolicyError(f"cvar_alpha must lie strictly in (0, 1), got {cvar_alpha!r}")
        if risk_aversion is None:
            # Minimise the chosen risk measure outright — the well-conditioned
            # way to ask for a minimum-risk portfolio (see cvar._validated_risk_aversion).
            aversion = None
        else:
            aversion = float(risk_aversion)
            if not math.isfinite(aversion) or aversion < 0.0:
                raise PolicyError(
                    "risk_aversion must be non-negative and finite, or None for a pure "
                    f"minimum-risk objective; got {risk_aversion!r}"
                )
        if target_return is not None:
            target = float(target_return)
            if not math.isfinite(target):
                raise PolicyError(f"target_return must be finite, got {target_return!r}")
        if max_pod_weight is not None:
            cap = float(max_pod_weight)
            if not math.isfinite(cap) or not 0.0 < cap <= 1.0:
                raise PolicyError(f"max_pod_weight must lie in (0, 1], got {max_pod_weight!r}")
        # apply_ladder=False is permitted, but only as a deliberate diagnostic:
        # the SPEC §11 dynamic-vs-static counterfactual needs a ladder-free arm
        # to isolate what the ladder itself cost or saved. It is not a supported
        # production configuration, which is why the default is True.
        if not isinstance(apply_ladder, bool):
            raise PolicyError("apply_ladder must be a bool")
        if not isinstance(shrink_covariance, bool):
            raise PolicyError("shrink_covariance must be a bool")

        object.__setattr__(self, "method", method)
        object.__setattr__(self, "scaling", active_scaling)
        object.__setattr__(self, "hysteresis", active_hysteresis)
        object.__setattr__(self, "tilt_table", active_table)
        object.__setattr__(self, "rotation_table", rotation_table)
        object.__setattr__(self, "pod_families", active_families)
        object.__setattr__(self, "shrink_covariance", shrink_covariance)
        object.__setattr__(self, "cvar_alpha", alpha)
        object.__setattr__(self, "risk_aversion", aversion)
        object.__setattr__(self, "target_return", None if target_return is None else float(target_return))
        object.__setattr__(self, "max_pod_weight", None if max_pod_weight is None else float(max_pod_weight))
        object.__setattr__(self, "apply_ladder", apply_ladder)

    def __setattr__(self, name: str, value: object) -> None:  # pragma: no cover - guard
        raise AttributeError("AllocationPolicy is immutable")

    @classmethod
    def static_baseline(cls) -> "AllocationPolicy":
        """The "static equal-risk" arm of the SPEC §11 dynamic-vs-static counterfactual.

        Risk parity with every discretionary overlay switched off: no
        performance scaling, no regime tilts, no ladder. Whatever the dynamic
        allocator earns, it has to earn against this.
        """
        return cls(
            method=METHOD_RISK_PARITY,
            scaling=ScalingPolicy.neutral(),
            tilt_table=RegimeTiltTable.neutral(),
            apply_ladder=False,
        )

    def requires_cvxpy(self) -> bool:
        return self.method in (METHOD_MEAN_CVAR, METHOD_MEAN_VARIANCE)

    def __repr__(self) -> str:
        return (
            f"AllocationPolicy(method={self.method!r}, shrink_covariance={self.shrink_covariance}, "
            f"cvar_alpha={self.cvar_alpha}, risk_aversion={self.risk_aversion}, "
            f"target_return={self.target_return}, max_pod_weight={self.max_pod_weight}, "
            f"apply_ladder={self.apply_ladder}, scaling={self.scaling!r}, "
            f"hysteresis={self.hysteresis!r}, tilt_table={self.tilt_table!r}, "
            f"rotation_table={self.rotation_table!r}, pod_families={self.pod_families!r})"
        )
