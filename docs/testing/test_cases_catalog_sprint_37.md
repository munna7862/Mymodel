# Sprint 37 acceptance cases

- Every family contains two sources, three alternative subjects and both source orders. Labels must follow content after reversal. Train, validation, held-out and previous pilot names must be disjoint.
- Reject invalid or incomplete predictions. A constant A policy must score one third with no correct reversals. A perfect policy must pass all orders and abstentions.
- Independently recompute the validation winner, paired scores, change counts and class balance. Never select against held-out predictions.
- Replay Sprint 36 hashes and decisions. Inspect choice-token boundaries, conditional probabilities, gradient norms and nonzero learned updates. Verify the saved winner on validation after reload.
- Record trial hardware limits and failures. Keep the main regression free of CUDA dependencies. Require technical and safety signoff.
- Verify each transfer set has new identifiers, matched labels, both source orders and no changes to the selected model. Recompute all secondary metrics without tuning.
