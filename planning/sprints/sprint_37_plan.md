# Sprint 37 | Learning diagnostics and source-order bias

Build on merged PR #44. The Sprint 36 base and adapter always chose A. Establish whether the model can learn the same synthetic evidence task before scaling. Keep production untouched.

| Story | Acceptance |
| --- | --- |
| 37.1 Diagnose | Replay the original adapter and base on the original questions. Check answer tokenization, conditional choice probabilities, score margins and changes even if decisions coincide. |
| 37.2 Prevent leakage | Generate balanced, randomized counterfactual examples including reversed sources and neither. Keep all variants and identifiers in one split. Reserve fresh held-out families for the final comparison. |
| 37.3 Validate learning | Measure gradients, actual weight updates and a deliberate 18-example memorization run. Investigate any failure to reach 95% training accuracy. |
| 37.4 Compare | Run at least two bounded LoRA configurations, select by validation only and compare the saved and reloaded winner against the unadapted model on fresh questions. Report gains, regressions, abstention, source accuracy and order consistency. Record negative outcomes. |
| 37.5 Accept | Demonstrate improved held-out accuracy over base and constant selection. Retain the Sprint 36 controls for power, thermal, memory, local artifacts and exclusion. Require offline tests, independent technical and security reviews and CI. No deployment or promotion. |
| 37.6 Probe transfer | Added after the primary evaluation. Freeze the winner and test longer identifiers, paraphrased questions and distractors mentioning the right subject with the wrong property. Publish results separately without reselection. |

The 135M pilot is a diagnostic of source selection. Training on real private data, scaling to 3B, and production promotion are outside this sprint.
