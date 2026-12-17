"""Architecture and multi-task loss design for AgriClaim AI Model C (Crop Condition Assessment).

DESIGN ONLY — do not invoke training from this module.

Shared EfficientNet-B0 backbone feeding three task-specific heads grounded in manual EotG labels:
  1. growth_stage_head: 4-class classification (S, V, F, M) via weighted CrossEntropyLoss.
  2. drought_head:
       - drought_binary_head: 1 logit for manual drought presence (damage == 'DR') via weighted BCEWithLogitsLoss.
       - drought_severity_head: 10 ordinal decile thresholds (>=10% .. >=100%) masked to consistent
         manual DR plots (damage == 'DR' & extent > 0) via masked ordinal BCEWithLogitsLoss.
  3. disturbance_head: 4 multi-label logits (is_good_condition, is_weed_disturbance,
     is_drought_disturbance, is_nutrient_deficient) via weighted multi-label BCEWithLogitsLoss.
"""

from __future__ import annotations

import torch
import torch.nn as nn
import torch.nn.functional as F
from torchvision.models import EfficientNet_B0_Weights, efficientnet_b0


class CropConditionModel(nn.Module):
    """EfficientNet-B0 backbone with growth-stage, drought, and multi-label disturbance heads."""

    def __init__(
        self,
        num_growth_classes: int = 4,
        num_disturbance_targets: int = 4,
        num_drought_thresholds: int = 10,
        pretrained: bool = True,
        dropout: float = 0.30,
    ) -> None:
        super().__init__()
        weights = EfficientNet_B0_Weights.IMAGENET1K_V1 if pretrained else None
        backbone = efficientnet_b0(weights=weights)
        self.features = backbone.features
        self.avgpool = backbone.avgpool
        in_features = int(backbone.classifier[1].in_features)  # 1280 for EfficientNet-B0

        self.shared_norm = nn.LayerNorm(in_features)
        self.shared_dropout = nn.Dropout(p=dropout)

        # Head 1: 4-class phenology growth stage (S, V, F, M)
        self.growth_stage_head = nn.Sequential(
            nn.Linear(in_features, 256),
            nn.SiLU(inplace=True),
            nn.Dropout(p=dropout * 0.5),
            nn.Linear(256, num_growth_classes),
        )

        # Head 2: Manual drought presence (1 logit) + conditional ordinal decile severity (10 logits)
        self.drought_binary_head = nn.Sequential(
            nn.Linear(in_features, 256),
            nn.SiLU(inplace=True),
            nn.Dropout(p=dropout * 0.5),
            nn.Linear(256, 1),
        )
        self.drought_severity_head = nn.Sequential(
            nn.Linear(in_features, 256),
            nn.SiLU(inplace=True),
            nn.Dropout(p=dropout * 0.5),
            nn.Linear(256, num_drought_thresholds),
        )

        # Head 3: 4-target multi-label condition/disturbance classification
        self.disturbance_head = nn.Sequential(
            nn.Linear(in_features, 256),
            nn.SiLU(inplace=True),
            nn.Dropout(p=dropout * 0.5),
            nn.Linear(256, num_disturbance_targets),
        )

    def extract_embedding(self, x: torch.Tensor) -> torch.Tensor:
        feats = self.features(x)
        pooled = torch.flatten(self.avgpool(feats), 1)
        return self.shared_dropout(self.shared_norm(pooled))

    def forward(self, x: torch.Tensor) -> dict[str, torch.Tensor]:
        emb = self.extract_embedding(x)

        growth_logits = self.growth_stage_head(emb)
        drought_logit = self.drought_binary_head(emb).squeeze(-1)
        severity_logits = self.drought_severity_head(emb)
        severity_probs = torch.sigmoid(severity_logits)
        # Expected severity % over 10 decile bins (0..100%)
        predicted_drought_extent = severity_probs.sum(dim=1) * 10.0

        disturbance_logits = self.disturbance_head(emb)

        return {
            "embedding": emb,
            "growth_logits": growth_logits,
            "drought_logit": drought_logit,
            "drought_prob": torch.sigmoid(drought_logit),
            "drought_severity_logits": severity_logits,
            "drought_severity_threshold_probs": severity_probs,
            "predicted_drought_extent": predicted_drought_extent,
            "disturbance_logits": disturbance_logits,
            "disturbance_probs": torch.sigmoid(disturbance_logits),
        }


class CropConditionMultiTaskLoss(nn.Module):
    """Masked, class-imbalance-aware multi-task loss for Model C manual ground truth."""

    def __init__(
        self,
        growth_class_weights: torch.Tensor | None = None,
        drought_pos_weight: torch.Tensor | None = None,
        disturbance_pos_weights: torch.Tensor | None = None,
        growth_loss_weight: float = 1.0,
        drought_loss_weight: float = 1.0,
        drought_severity_loss_weight: float = 0.5,
        disturbance_loss_weight: float = 1.0,
        label_smoothing: float = 0.05,
    ) -> None:
        super().__init__()
        self.register_buffer("growth_class_weights", growth_class_weights)
        self.register_buffer("drought_pos_weight", drought_pos_weight)
        self.register_buffer("disturbance_pos_weights", disturbance_pos_weights)

        self.growth_loss_weight = growth_loss_weight
        self.drought_loss_weight = drought_loss_weight
        self.drought_severity_loss_weight = drought_severity_loss_weight
        self.disturbance_loss_weight = disturbance_loss_weight
        self.label_smoothing = label_smoothing

    def forward(
        self,
        outputs: dict[str, torch.Tensor],
        growth_label: torch.Tensor,
        growth_valid: torch.Tensor,
        drought_label: torch.Tensor,
        drought_valid: torch.Tensor,
        drought_severity_ordinal: torch.Tensor,
        drought_severity_valid: torch.Tensor,
        disturbance_targets: torch.Tensor,
        disturbance_valid: torch.Tensor,
    ) -> dict[str, torch.Tensor]:
        device = outputs["growth_logits"].device
        zero = torch.zeros((), device=device, dtype=outputs["growth_logits"].dtype)

        # 1. Growth-stage 4-class weighted cross-entropy
        if growth_valid.any():
            g_loss = F.cross_entropy(
                outputs["growth_logits"][growth_valid],
                growth_label[growth_valid],
                weight=self.growth_class_weights,
                label_smoothing=self.label_smoothing,
            )
        else:
            g_loss = zero

        # 2a. Binary drought detection BCEWithLogitsLoss
        if drought_valid.any():
            dr_loss = F.binary_cross_entropy_with_logits(
                outputs["drought_logit"][drought_valid],
                drought_label[drought_valid],
                pos_weight=self.drought_pos_weight,
            )
        else:
            dr_loss = zero

        # 2b. Conditional ordinal drought severity loss (strictly masked to manual DR & extent > 0)
        if drought_severity_valid.any():
            sev_loss = F.binary_cross_entropy_with_logits(
                outputs["drought_severity_logits"][drought_severity_valid],
                drought_severity_ordinal[drought_severity_valid],
            )
        else:
            sev_loss = zero

        # 3. 4-target multi-label disturbance BCEWithLogitsLoss
        if disturbance_valid.any():
            dist_loss = F.binary_cross_entropy_with_logits(
                outputs["disturbance_logits"][disturbance_valid],
                disturbance_targets[disturbance_valid],
                pos_weight=self.disturbance_pos_weights,
            )
        else:
            dist_loss = zero

        total = (
            self.growth_loss_weight * g_loss
            + self.drought_loss_weight * dr_loss
            + self.drought_severity_loss_weight * sev_loss
            + self.disturbance_loss_weight * dist_loss
        )
        return {
            "loss": total,
            "growth_loss": g_loss.detach(),
            "drought_loss": dr_loss.detach(),
            "drought_severity_loss": sev_loss.detach(),
            "disturbance_loss": dist_loss.detach(),
        }


def compute_proxy_distillation_loss(
    outputs: dict[str, torch.Tensor],
    proxy_growth_probs: torch.Tensor,
    proxy_drought_prob: torch.Tensor,
    proxy_disturbance_probs: torch.Tensor,
) -> torch.Tensor:
    """Separated soft-target distillation loss for optional ML-proxy ablation experiments only."""
    g_kl = F.kl_div(
        F.log_softmax(outputs["growth_logits"], dim=1),
        proxy_growth_probs,
        reduction="batchmean",
    )
    dr_bce = F.binary_cross_entropy_with_logits(outputs["drought_logit"], proxy_drought_prob)
    dist_bce = F.binary_cross_entropy_with_logits(outputs["disturbance_logits"], proxy_disturbance_probs)
    return g_kl + dr_bce + dist_bce
