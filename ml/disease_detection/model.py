"""Crop-conditioned EfficientNet-B0 architecture for AgriClaim AI Model A."""

from __future__ import annotations

import torch
import torch.nn as nn
from torchvision.models import EfficientNet_B0_Weights, efficientnet_b0


class CropConditionedDiseaseModel(nn.Module):
    """Shared EfficientNet-B0 backbone with 15-crop and 53-condition heads + crop-conditioned mask."""

    def __init__(
        self,
        num_crops: int,
        num_conditions: int,
        crop_condition_mask: torch.Tensor,
        pretrained: bool = True,
        dropout: float = 0.3,
    ) -> None:
        super().__init__()
        weights = EfficientNet_B0_Weights.IMAGENET1K_V1 if pretrained else None
        backbone = efficientnet_b0(weights=weights)

        self.features = backbone.features
        self.avgpool = backbone.avgpool
        in_features = backbone.classifier[1].in_features  # 1280 for EfficientNet-B0

        self.shared_dropout = nn.Dropout(p=dropout)
        self.crop_head = nn.Sequential(
            nn.Linear(in_features, 256),
            nn.SiLU(inplace=True),
            nn.Dropout(p=dropout * 0.5),
            nn.Linear(256, num_crops),
        )
        self.condition_head = nn.Sequential(
            nn.Linear(in_features, 512),
            nn.SiLU(inplace=True),
            nn.Dropout(p=dropout * 0.5),
            nn.Linear(512, num_conditions),
        )

        # Boolean mask [num_crops, num_conditions]: True iff condition belongs to crop
        if crop_condition_mask.shape != (num_crops, num_conditions):
            raise ValueError(
                f"Expected mask shape {(num_crops, num_conditions)}, got {tuple(crop_condition_mask.shape)}"
            )
        self.register_buffer("crop_condition_mask", crop_condition_mask.bool())

    def extract_features(self, x: torch.Tensor) -> torch.Tensor:
        x = self.features(x)
        x = self.avgpool(x)
        x = torch.flatten(x, 1)
        return self.shared_dropout(x)

    def forward(
        self,
        x: torch.Tensor,
        crop_ids: torch.Tensor | None = None,
    ) -> dict[str, torch.Tensor]:
        """Forward pass returning crop logits, raw condition logits, and crop-masked condition logits."""
        feats = self.extract_features(x)
        crop_logits = self.crop_head(feats)
        condition_logits = self.condition_head(feats)

        # Determine conditioning crop: explicit crop_ids if given, else top predicted crop
        active_crop_ids = crop_ids if crop_ids is not None else torch.argmax(crop_logits, dim=1)
        valid_mask = self.crop_condition_mask[active_crop_ids]  # [B, num_conditions]
        # -30.0 gives ~9e-14 softmax weight (safe in FP16) without blowing up CE loss
        masked_condition_logits = condition_logits.masked_fill(~valid_mask, -30.0)

        return {
            "crop_logits": crop_logits,
            "condition_logits": condition_logits,
            "masked_condition_logits": masked_condition_logits,
            "valid_mask": valid_mask,
            "active_crop_ids": active_crop_ids,
        }
