"""Unified crop assessment service orchestrating Model A, Model B, and Model C.

Solves cross-model bare-module namespace collisions (each model package uses internal
`from config/dataset/model/utils import ...` imports) by loading each `predict.py` inside
an isolated module alias without modifying any files in ml/. Preserves per-model
preprocessing, reuses cached model weights across requests, supports CPU/GPU device
selection with optional CPU fallback, and handles failures independently per model.
"""

from __future__ import annotations

import importlib.util
import sys
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import torch

from app.core.config import BackendSettings, get_settings

_COLLIDING_BARE_MODULES = ("config", "dataset", "model", "utils", "predict")

MODEL_SPECS = {
    "disease_detection": {
        "dir_name": "disease_detection",
        "fn_name": "predict_crop_disease",
        "cache_attr": "_load_inference_bundle",
        "display_name": "Model A (Crop Disease)",
    },
    "crop_damage": {
        "dir_name": "crop_damage",
        "fn_name": "predict_crop_damage",
        "cache_attr": "_load_bundle",
        "display_name": "Model B (Crop Damage)",
    },
    "crop_condition": {
        "dir_name": "crop_condition",
        "fn_name": "predict_crop_condition",
        "cache_attr": "_load_bundle",
        "display_name": "Model C (Crop Condition)",
    },
}


@dataclass
class _LoadedModelHandle:
    key: str
    module: Any | None = None
    predict_fn: Any | None = None
    device: str | None = None
    loaded: bool = False
    checkpoint_available: bool = False
    load_error: str | None = None


def _resolve_device(preference: str, allow_cpu_fallback: bool = True) -> torch.device:
    pref = (preference or "auto").strip().lower()
    if pref not in {"auto", "cuda", "cpu"}:
        raise ValueError(f"Unsupported device preference '{preference}'. Use 'auto', 'cuda', or 'cpu'.")
    if pref == "cpu":
        return torch.device("cpu")
    if torch.cuda.is_available():
        return torch.device("cuda")
    if pref == "cuda" and not allow_cpu_fallback:
        raise RuntimeError("CUDA requested explicitly and allow_cpu_fallback=False, but CUDA is unavailable.")
    return torch.device("cpu")


def _load_isolated_predict_module(package_dir: Path, alias: str) -> Any:
    """Load `<package_dir>/predict.py` cleanly without polluting sibling model imports."""
    predict_path = package_dir / "predict.py"
    if not predict_path.exists():
        raise FileNotFoundError(f"Inference entrypoint not found: {predict_path}")

    for name in _COLLIDING_BARE_MODULES:
        sys.modules.pop(name, None)

    sys.path.insert(0, str(package_dir))
    try:
        spec = importlib.util.spec_from_file_location(alias, predict_path)
        if spec is None or spec.loader is None:
            raise ImportError(f"Could not create module spec for {predict_path}")
        mod = importlib.util.module_from_spec(spec)
        sys.modules[alias] = mod
        spec.loader.exec_module(mod)
        return mod
    finally:
        if sys.path and sys.path[0] == str(package_dir):
            sys.path.pop(0)
        for name in _COLLIDING_BARE_MODULES:
            sys.modules.pop(name, None)


class CropAssessmentService:
    """Singleton-friendly orchestrator for Model A, Model B, and Model C."""

    def __init__(self, settings: BackendSettings | None = None) -> None:
        self.settings = settings or get_settings()
        self._lock = threading.RLock()
        self._active_device: str | None = None
        self._handles: dict[str, _LoadedModelHandle] = {
            k: _LoadedModelHandle(key=k) for k in MODEL_SPECS
        }

    def _checkpoint_path(self, key: str) -> Path:
        return self.settings.ml_root / MODEL_SPECS[key]["dir_name"] / "artifacts" / "checkpoints" / "best_model.pt"

    def _clear_module_cache(self, handle: _LoadedModelHandle) -> None:
        if handle.module is None:
            return
        cache_fn = getattr(handle.module, MODEL_SPECS[handle.key]["cache_attr"], None)
        if cache_fn is not None and hasattr(cache_fn, "cache_clear"):
            cache_fn.cache_clear()

    def load_models(
        self,
        device_preference: str | None = None,
        force_reload: bool = False,
    ) -> dict[str, _LoadedModelHandle]:
        """Load and warm up all three model weights onto the chosen device once."""
        with self._lock:
            pref = device_preference or self.settings.device_preference
            target_device = _resolve_device(pref, allow_cpu_fallback=self.settings.allow_cpu_fallback)
            target_str = str(target_device)

            device_changed = self._active_device is not None and self._active_device != target_str
            for key, spec in MODEL_SPECS.items():
                h = self._handles[key]
                ckpt_path = self._checkpoint_path(key)
                h.checkpoint_available = ckpt_path.exists()

                if h.loaded and not force_reload and not device_changed:
                    continue

                try:
                    if h.module is None or force_reload:
                        pkg_dir = self.settings.ml_root / spec["dir_name"]
                        mod = _load_isolated_predict_module(pkg_dir, f"_agriclaim_{key}_predict")
                        h.module = mod
                        h.predict_fn = getattr(mod, spec["fn_name"])
                    else:
                        mod = h.module

                    # Clear per-model @lru_cache when switching devices or reloading
                    self._clear_module_cache(h)
                    # Override get_device binding inside isolated predict module without modifying source files
                    mod.get_device = lambda d=target_device: d

                    # Warm the cached model bundle directly into memory
                    cache_fn = getattr(mod, spec["cache_attr"])
                    cache_fn(str(self.settings.agriclaim_root), str(ckpt_path))

                    h.device = target_str
                    h.loaded = True
                    h.load_error = None
                except Exception as exc:
                    h.loaded = False
                    h.device = None
                    h.load_error = f"{type(exc).__name__}: {exc}"

            self._active_device = target_str
            return dict(self._handles)

    def _run_single_model(
        self,
        key: str,
        image_path: Path,
        target_device: torch.device,
        crop_name: str | None = None,
    ) -> tuple[dict[str, Any] | None, dict[str, Any]]:
        h = self._handles[key]
        t0 = time.perf_counter()
        if not h.loaded or h.predict_fn is None:
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            return None, {
                "status": "failed",
                "device": h.device or str(target_device),
                "latency_ms": latency_ms,
                "error": h.load_error or f"{MODEL_SPECS[key]['display_name']} failed to load.",
            }

        try:
            if key == "disease_detection":
                res = h.predict_fn(
                    image_path=image_path,
                    crop_name=crop_name,
                    checkpoint_path=self._checkpoint_path(key),
                    agriclaim_root=self.settings.agriclaim_root,
                )
            else:
                res = h.predict_fn(
                    image_path=image_path,
                    checkpoint_path=self._checkpoint_path(key),
                    agriclaim_root=self.settings.agriclaim_root,
                )
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            return res, {
                "status": "success",
                "device": h.device or str(target_device),
                "latency_ms": latency_ms,
                "error": None,
            }
        except Exception as exc:
            # Optional CUDA runtime fallback to CPU if permitted
            is_cuda_err = target_device.type == "cuda" and (
                "cuda" in str(exc).lower() or "out of memory" in str(exc).lower()
            )
            if is_cuda_err and self.settings.allow_cpu_fallback and h.module is not None:
                try:
                    torch.cuda.empty_cache()
                    cpu_dev = torch.device("cpu")
                    self._clear_module_cache(h)
                    h.module.get_device = lambda d=cpu_dev: d
                    h.device = "cpu"
                    if key == "disease_detection":
                        res = h.predict_fn(
                            image_path=image_path,
                            crop_name=crop_name,
                            checkpoint_path=self._checkpoint_path(key),
                            agriclaim_root=self.settings.agriclaim_root,
                        )
                    else:
                        res = h.predict_fn(
                            image_path=image_path,
                            checkpoint_path=self._checkpoint_path(key),
                            agriclaim_root=self.settings.agriclaim_root,
                        )
                    latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                    res.setdefault("warnings", []).append(
                        f"Executed {MODEL_SPECS[key]['display_name']} via CPU fallback after CUDA runtime error."
                    )
                    return res, {
                        "status": "success",
                        "device": "cpu",
                        "latency_ms": latency_ms,
                        "error": None,
                    }
                except Exception as cpu_exc:
                    exc = cpu_exc

            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            return None, {
                "status": "failed",
                "device": h.device or str(target_device),
                "latency_ms": latency_ms,
                "error": f"{type(exc).__name__}: {exc}",
            }

    def generate_crop_assessment(
        self,
        image_path: str | Path,
        crop_name: str | None = None,
        image_id: str | None = None,
        device: str | None = None,
    ) -> dict[str, Any]:
        """Run Model A, Model B, and Model C independently on one image."""
        img_p = Path(image_path)
        if not img_p.exists():
            raise FileNotFoundError(f"Image file not found: {img_p}")

        resolved_id = image_id or str(uuid.uuid4())
        t_start = time.perf_counter()

        with self._lock:
            pref = device or self.settings.device_preference
            target_device = _resolve_device(pref, allow_cpu_fallback=self.settings.allow_cpu_fallback)
            self.load_models(device_preference=pref)

            disease_res, disease_st = self._run_single_model(
                "disease_detection", img_p, target_device, crop_name=crop_name
            )
            damage_res, damage_st = self._run_single_model("crop_damage", img_p, target_device)
            condition_res, condition_st = self._run_single_model("crop_condition", img_p, target_device)

        total_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
        statuses = {
            "disease_detection": disease_st,
            "crop_damage": damage_st,
            "crop_condition": condition_st,
        }
        success_count = sum(1 for s in statuses.values() if s["status"] == "success")
        if success_count == 3:
            overall_status = "success"
        elif success_count > 0:
            overall_status = "partial_success"
        else:
            overall_status = "failed"

        # Determine reported crop_name strictly from verified Model A output or declared input
        resolved_crop_name: str | None = None
        if disease_res is not None:
            resolved_crop_name = disease_res.get("conditioning_crop_used") or disease_res.get("predicted_crop")
        elif crop_name and crop_name.strip():
            resolved_crop_name = crop_name.strip().lower()

        # Strictly per-model confidence metrics (never combined into a synthetic overall score)
        model_confidences: dict[str, Any] = {
            "disease_detection": (
                {
                    "crop_confidence": float(disease_res["predicted_crop_confidence"]),
                    "condition_confidence": float(disease_res["confidence"]),
                }
                if disease_res is not None
                else None
            ),
            "crop_damage": (
                {
                    "damage_confidence": float(damage_res["confidence"]),
                }
                if damage_res is not None
                else None
            ),
            "crop_condition": (
                {
                    "growth_stage_confidence": float(condition_res["growth_stage"]["confidence"]),
                    "drought_probability": float(condition_res["drought"]["probability"]),
                    "disturbance_scores": dict(condition_res["disturbances"]["scores"]),
                }
                if condition_res is not None
                else None
            ),
        }

        # Aggregate warnings cleanly without losing domain notices or failure reasons
        warnings: list[str] = []
        if disease_res is not None:
            for w in disease_res.get("warnings", []):
                warnings.append(f"[Model A] {w}")
        else:
            warnings.append(f"[Model A] Inference failed: {disease_st['error']}")

        if damage_res is not None:
            for w in damage_res.get("warnings", []):
                warnings.append(f"[Model B] {w}")
            if damage_res.get("unsupported_classes_notice"):
                warnings.append(f"[Model B Notice] {damage_res['unsupported_classes_notice']}")
        else:
            warnings.append(f"[Model B] Inference failed: {damage_st['error']}")

        if condition_res is not None:
            for w in condition_res.get("warnings", []):
                warnings.append(f"[Model C] {w}")
            if condition_res.get("unsupported_domain_notice"):
                warnings.append(f"[Model C Notice] {condition_res['unsupported_domain_notice']}")
        else:
            warnings.append(f"[Model C] Inference failed: {condition_st['error']}")

        return {
            "image_id": resolved_id,
            "crop_name": resolved_crop_name,
            "disease_assessment": disease_res,
            "damage_assessment": damage_res,
            "condition_assessment": condition_res,
            "model_confidences": model_confidences,
            "warnings": warnings,
            "processing_status": {
                "overall_status": overall_status,
                "device_requested": str(target_device),
                "total_latency_ms": total_ms,
                "models": statuses,
            },
        }

    def get_health_status(self) -> dict[str, Any]:
        """Report model loading state and device telemetry without exposing sensitive system info."""
        with self._lock:
            if self._active_device is None:
                self.load_models()

            loaded_count = sum(1 for h in self._handles.values() if h.loaded)
            if loaded_count == 3:
                status = "healthy"
            elif loaded_count > 0:
                status = "degraded"
            else:
                status = "unhealthy"

            cuda_ok = torch.cuda.is_available()
            gpu_name = None
            mem_free_mib = None
            mem_total_mib = None
            if cuda_ok:
                try:
                    gpu_name = torch.cuda.get_device_name(0)
                    free_b, total_b = torch.cuda.mem_get_info(0)
                    mem_free_mib = round(free_b / (1024**2), 1)
                    mem_total_mib = round(total_b / (1024**2), 1)
                except Exception:
                    pass

            return {
                "status": status,
                "active_device": self._active_device or "uninitialized",
                "cuda_available": cuda_ok,
                "gpu_name": gpu_name,
                "gpu_memory_free_mib": mem_free_mib,
                "gpu_memory_total_mib": mem_total_mib,
                "models": {
                    key: {
                        "loaded": h.loaded,
                        "checkpoint_available": h.checkpoint_available,
                        "device": h.device,
                        "load_error": h.load_error,
                    }
                    for key, h in self._handles.items()
                },
            }


_DEFAULT_SERVICE: CropAssessmentService | None = None
_SERVICE_INIT_LOCK = threading.Lock()


def get_assessment_service() -> CropAssessmentService:
    """Return shared CropAssessmentService instance so weights are loaded once."""
    global _DEFAULT_SERVICE
    with _SERVICE_INIT_LOCK:
        if _DEFAULT_SERVICE is None:
            _DEFAULT_SERVICE = CropAssessmentService()
        return _DEFAULT_SERVICE


def generate_crop_assessment(
    image_path: str | Path,
    crop_name: str | None = None,
    image_id: str | None = None,
    device: str | None = None,
) -> dict[str, Any]:
    """Module-level reusable assessment API delegating to the cached service."""
    return get_assessment_service().generate_crop_assessment(
        image_path=image_path,
        crop_name=crop_name,
        image_id=image_id,
        device=device,
    )
