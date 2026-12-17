# Model A Per-Domain Evaluation Summary

**Checkpoint:** `D:\main\all_projects\Resume_Project1\AgriClaim-AI\ml\disease_detection\artifacts\checkpoints\best_model.pt` | **Input Size:** `256x256`

| Domain Test Set | Samples | Classes | Crop Acc | Cond Acc (Auto Crop) | Balanced Acc | Macro Prec | Macro Recall | Macro F1 | Cond Acc (Declared Crop) | Macro F1 (Declared Crop) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| PlantVillage | 8,143 | 38 | 0.9988 | 0.9915 | 0.9913 | 0.9868 | 0.9913 | 0.9888 | 0.9925 | 0.9897 |
| Clean PlantDoc | 181 | 22 | 0.8122 | 0.7238 | 0.7295 | 0.8026 | 0.7295 | 0.7409 | 0.8840 | 0.8905 |
| Rice & Maize | 125 | 17 | 0.9520 | 0.7760 | 0.7731 | 0.8156 | 0.7731 | 0.7848 | 0.7840 | 0.7921 |
| Rice & Maize (5-Fold CV Ensemble) | 125 | 17 | 0.9600 | 0.7920 | 0.7899 | 0.8239 | 0.7899 | 0.7931 | — | — |