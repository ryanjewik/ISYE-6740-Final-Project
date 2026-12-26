# Improvements: from the project's findings to the app

Work done after the course project, aimed at the
[wanikanianiki](https://github.com/ryanjewik/wanikanianiki) app.

| File | What it is |
| --- | --- |
| [`TODO.md`](TODO.md) | The build plan, in order: make generation failures visible, fix the practice-answer bug, tagged answer choices, FSRS timing, the daily plan, keeping the app and WaniKani separate, grammar memory and confusable pairs, smarter picking, a ranking model in shadow mode, measuring whether it helps, then migrating the pipeline to Step Functions with LangGraph and LangChain inside, observability in X-Ray, and weekly drift checks and retraining in a SageMaker pipeline. |
| [`wanikanianiki-architecture.png`](wanikanianiki-architecture.png) | One-page diagram of the planned system: the app and its LangGraph flows, the daily Step Functions run with the question agent, weekly SageMaker retraining, the stores and outside APIs, and observability. |
| [`compare_models.py`](compare_models.py) | Do tree models or an SVM beat the project's logistic regression? Reuses `../project/`'s code and data; writes `results/more_models.csv`. |
| [`embedding_check.py`](embedding_check.py) | Runs the planned embedding model (`intfloat/multilingual-e5-small`, via ONNX Runtime) on a few grammar points and words with known answers, and checks that confusable pairs come out closer than unrelated ones. `--quantize` also checks the int8 copy planned for Lambda. |

## Run

```
pip install pandas numpy scipy scikit-learn                     # compare_models.py
python compare_models.py                                       # needs ../project/data/

pip install onnxruntime "tokenizers<1" huggingface_hub numpy onnx  # embedding_check.py
python embedding_check.py --quantize                           # downloads the model (~470 MB)
```

`embedding_check.py` exits with code 1 if any check fails. Its fixed examples (ために / ように vs
ばかり, はず / べき vs ておく, 始める / 開始する vs 待つ) are a sanity check, not a benchmark; the
real test is whether the pairs it suggests match the confusions your answers confirm (TODO step 6d).
