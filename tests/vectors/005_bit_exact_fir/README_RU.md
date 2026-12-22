# Векторы эксперимента 005

[English](README.md) · [Руководство](../../../experiments/005_bit_exact_fir/README_RU.md)

Каталог содержит побайтовый снимок `verification/vectors/fir_q15_profiles` из [cpp-dsp-showcase](https://github.com/Lay007/cpp-dsp-showcase). Генератор и описание колонок находятся там. В `vectors.lock.json` записаны исходный коммит и SHA-256 каждого файла. Не редактируйте CSV здесь.

```sh
python experiments/005_bit_exact_fir/scripts/vectors.py
python experiments/005_bit_exact_fir/scripts/vectors.py --source ../cpp-dsp-showcase
```

Первой команде достаточно этого репозитория. Вторая дополнительно сравнивает снимок с исходным репозиторием.
