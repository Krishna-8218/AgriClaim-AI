"""Model B architecture & masked multi-task loss design (design only; no training).

Evaluates EfficientNet-B0 with two task-specific heads:
  1. Damage category classification head (6 classes: G + WD, DR, ND, PS, DS).
  2. Damage extent head supporting cumulative ordinal classification across 10%
     deciles (recommended) or continuous [0, 1] regression.
"""

from __future__ import annotations

import torch
import torch.nn as nn
import torch.nn.functional as F
from torchvision.models import EfficientNet_B0_Weights, efficientnet_b0


class CropDamageAssessmentModel(nn.Module):
    """Shared EfficientNet-B0 backbone with separate damage category and extent heads."""

    def __init__(
        self,
        num_damage_classes: int = 6,
        num_extent_thresholds: int = 10,
        extent_mode: str = "ordinal",
        pretrained: bool = True,
        dropout: float = 0.30,
    ) -> None:
        super().__init__()
        if extent_mode not in ("ordinal", "regression"):
            raise ValueError(f"Unsupported extent_mode '{extent_mode}'; choose 'ordinal' or 'regression'.")

        weights = EfficientNet_B0_Weights.IMAGENET1K_V1 if pretrained else None
        backbone = efficientnet_b0(weights=weights)

        self.features = backbone.features
        self.avgpool = backbone.avgpool
        in_features = backbone.classifier[1].in_features  # 1280
        self.extent_mode = extent_mode
        self.num_extent_thresholds = num_extent_thresholds

        self.shared_dropout = nn.Dropout(p=dropout)

        # Head 1: Damage category (G=no damage + WD/DR/ND/PS/DS)
        self.damage_head = nn.Sequential(
            nn.Linear(in_features, 256),
            nn.SiLU(inplace=True),
            nn.Dropout(p=dropout * 0.5),
            nn.Linear(256, num_damage_classes),
        )

        # Head 2: Extent estimation (ordinal 10-decile thresholds or scalar regression)
        out_dim = num_extent_thresholds if extent_mode == "ordinal" else 1
        self.extent_head = nn.Sequential(
            nn.Linear(in_features, 256),
            nn.SiLU(inplace=True),
            nn.Dropout(p=dropout * 0.5),
            nn.Linear(256, out_dim),
        )

    def extract_features(self, x: torch.Tensor) -> torch.Tensor:
        x = self.features(x)
        x = self.avgpool(x)
        x = torch.flatten(x, 1)
        return self.shared_dropout(x)

    def forward(self, x: torch.Tensor) -> dict[str, torch.Tensor]:
        feats = self.extract_features(x)
        damage_logits = self.damage_head(feats)
        extent_raw = self.extent_head(feats)

        if self.extent_mode == "ordinal":
            # Cumulative probabilities P(extent >= 10k) for k=1..10; expected extent in [0, 100]
            threshold_probs = torch.sigmoid(extent_raw)
            expected_extent = threshold_probs.sum(dim=1) * (100.0 / self.num_extent_thresholds)
            return {
                "damage_logits": damage_logits,
                "extent_logits": extent_raw,
                "extent_threshold_probs": threshold_probs,
                "predicted_extent": expected_extent,
            }

        # Regression mode: Sigmoid maps output to [0, 1] -> scaled to [0, 100]
        pred_norm = torch.sigmoid(extent_raw.squeeze(1))
        return {
            "damage_logits": damage_logits,
            "extent_pred_norm": pred_norm,
            "predicted_extent": pred_norm * 100.0,
        }


class CropDamageMultiTaskLoss(nn.Module):
    """Separate task-specific losses with explicit masking for missing labels."""

    def __init__(
        self,
        extent_mode: str = "ordinal",
        damage_loss_weight: float = 1.0,
        extent_loss_weight: float = 1.0,
        label_smoothing: float = 0.05,
        class_weights: torch.Tensor | None = None,
    ) -> None:
        super().__init__()
        self.extent_mode = extent_mode
        self.damage_loss_weight = damage_loss_weight
        self.extent_loss_weight = extent_loss_weight
        self.label_smoothing = label_smoothing
        if class_weights is not None:
            self.register_buffer("class_weights", class_weights.float())
        else:
            self.class_weights = None

    def forward(
        self,
        outputs: dict[str, torch.Tensor],
        damage_labels: torch.Tensor,
        damage_valid: torch.Tensor,
        extent_ordinal: torch.Tensor,
        extent_value: torch.Tensor,
        extent_valid: torch.Tensor,
    ) -> dict[str, torch.Tensor]:
        device = outputs["damage_logits"].device

        # 1. Masked Damage Classification Loss
        if damage_valid.any():
            d_loss = F.cross_entropy(
                outputs["damage_logits"][damage_valid].float(),
                damage_labels[damage_valid],
                weight=self.class_weights,
                label_smoothing=self.label_smoothing,
            )
        else:
            d_loss = torch.tensor(0.0, device=device)

        # 2. Masked Extent Loss (ordinal BCEWithLogits or SmoothL1 regression)
        if extent_valid.any():
            if self.extent_mode == "ordinal":
                e_loss = F.binary_cross_entropy_with_logits(
                    outputs["extent_logits"][extent_valid].float(),
                    extent_ordinal[extent_valid].float(),
                )
            else:
                e_loss = F.smooth_l1_loss(
                    outputs["extent_pred_norm"][extent_valid].float(),
                    extent_value[extent_valid].float(),
                    beta=0.05,
                )
        else:
            e_loss = torch.tensor(0.0, device=device)

        total_loss = self.damage_loss_weight * d_loss + self.extent_loss_weight * e_loss
        return {
            "loss": total_loss,
            "damage_loss": d_loss,
            "extent_loss": e_loss,
        }
