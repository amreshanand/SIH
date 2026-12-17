# V2 vs V3 vs V4 Honest Model Comparison

> Note: V2 and V3 were trained on 4 defect classes without a `CLEAN_ROAD` class; their 4-class accuracies and Clean-Road False-Positive rates below are reported separately rather than conflating distinct taxonomies into one number.

| Metric | V2 (Frozen Production Baseline) | V3 (Experimental) | V4 (`mobilenet_v3_large`) |
| :--- | :---: | :---: | :---: |
| Taxonomy | 4 classes (no clean-road class) | 4 classes (no clean-road class) | **5 classes (+ `CLEAN_ROAD` + `UNKNOWN`)** |
| Fresh 4-Defect Subset Accuracy | 0.5779 | 0.7131 | Measured inside 5-class test (`0.8942` overall) |
| Clean-Road False-Positive Rate | 0.8433 | 0.8134 | **`0.0821`** (gated `0.0299`) |
| Speed-Breaker False-Positive Rate | 0.8889 | 0.8889 | **`0.0222`** |
