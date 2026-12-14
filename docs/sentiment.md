# Interpreting the language model

## What goes into a flag?

1. Remove common Steam formatting tags and redact likely links, email addresses, handles and long numbers. This is a best-effort filter. Review excerpts remain user-written and can contain offensive language or personal information.
2. Score the start of each review as positive, neutral or negative. The app considers up to 5,000 characters and tokenizes up to 256 tokens per input. It uses the largest class score for the overall sentiment chart.
3. Split on sentence boundaries and contrast words such as “but”. Inspect up to eight clauses containing topic keywords. The nine categories are performance, bugs and crashes, servers, matchmaking, fair play, purchases, updates, community and gameplay. The exact vocabulary is in [gsi/nlp.py](../gsi/nlp.py).
4. Score the matched clauses with the same model. Record a topic once per review if its clause has a negative score of at least 0.55. A clause mentioning several topics applies its score to each one. A negative overall score alone creates no specific topic.
5. Flag a recommendation when its whole-review score reaches 0.55 negative or any topic clause reaches that threshold. Divide the number of flagged recommendations by the number of recommendations. For example, “I love this game but the servers are awful” can contain a server complaint despite a thumbs-up.

The threshold is an initial operating choice. The model score comes from a softmax and has not been calibrated on Steam. A score of 0.9 should not be presented as a verified 90% chance of dissatisfaction. Overall sentiment, topic counts and flags measure different things. A positive overall review can contribute a complaint, and counts across topics may exceed the number of reviews.

## Why a GPU helps

The tokenizer runs locally. The app deduplicates repeated model inputs, orders them by length to reduce padding and scores batches with PyTorch inference mode. CUDA uses up to 96 texts per batch at half precision. Apple MPS uses up to 32 texts in single precision. CPU uses up to 12. Repeated text still counts once per sampled review. Differences near the threshold can occur across devices.

The classifier stays fixed during the forecasting experiment. Its input excludes the thumb vote. The vote is separately used to measure the rate among recommended reviews and to score next-week forecasts. The small regression model fits on CPU.

## Validation limits

This is a hybrid of dictionary-based topic tagging and neural sentiment analysis. The classifier was trained for social media. Quoting a bug, joking about addiction, praising a recent fix or using gaming slang can fool the system. Extremely short reviews and ASCII art can carry little meaning. Unsupported topics are missed. Reviewers are self-selected.

A useful extension is to hand-label a held-out set by topic and tone, sample both flagged and unflagged reviews, have two reviewers resolve disagreements, and measure precision, recall and F1. Separate the annotation set from threshold tuning. Weekly forecasting errors and sentiment classification quality require different ground truth.

## Model provenance

[Cardiff NLP, Twitter-RoBERTa-base for Sentiment Analysis, updated 2022](https://huggingface.co/cardiffnlp/twitter-roberta-base-sentiment-latest). The model card describes English tweet pretraining and TweetEval sentiment fine-tuning. See [TweetEval, Barbieri et al., 2020](https://aclanthology.org/2020.findings-emnlp.148/) and [TimeLMs, Loureiro et al., 2022](https://aclanthology.org/2022.acl-demo.25/). The weights are available under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

The loader pins the [safetensors conversion](https://huggingface.co/cardiffnlp/twitter-roberta-base-sentiment-latest/tree/d616e2bdfcdb0ca89d9b6efc4909e1db063af290) and checks the weight file's SHA-256 before loading. Only tokenizer files, configuration and safetensors are requested. No model repository code runs. The project applies text preprocessing, topic rules and inference precision changes. It does not fine-tune or redistribute the original weights.
