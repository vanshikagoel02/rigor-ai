# Controlled corrective retrieval experiment

42 authored cases. All methods received the same initial evidence and final context limits. Times include warm model work and depend on hardware.

| Split | Method | Cases | Complete evidence / answerable | Successful repairs / repairable | Appropriate abstentions / needed | Median ms |
|---|---|---:|---:|---:|---:|---:|
| dev | Full | 14 | 9/9 | 6/6 | 3/5 | 64.6 |
| dev | Initial | 14 | 3/9 | 0/6 | 5/5 | 28.9 |
| dev | Naive expansion | 14 | 9/9 | 6/6 | 3/5 | 71.4 |
| dev | Targeted | 14 | 9/9 | 6/6 | 3/5 | 54.7 |
| test | Full | 28 | 11/18 | 5/12 | 10/10 | 136.5 |
| test | Initial | 28 | 6/18 | 0/12 | 10/10 | 39.6 |
| test | Naive expansion | 28 | 18/18 | 12/12 | 10/10 | 118.6 |
| test | Targeted | 28 | 18/18 | 12/12 | 10/10 | 103.3 |
