# Автоматический пайплайн 


## Модули  пайплайна

| Файл | Роль |
|---|---|
| `document_classifier.py` | Находит действующий договор + вспомогательные документы для account_id |
| `covenant_spec_extractor.py` | Разбивает Статья 6 на пункты (regex), для каждого — LLM извлекает kind/threshold/comparator/описание метрик |
| `hidden_facts_scanner.py` | Один LLM-вызов на сценарий: реклассификации, раскрытые суммы, KYC-пороги, курсы валют |
| `llm_marker_finder.py` | По описанию метрики находит нужные транзакции среди decoy |
| `generic_compute.py` | Считает actual/status по найденным транзакциям — без фиксированного списка имён метрик |
| `submission_builder.py` | Собирает `submission.json` строго по структуре шаблона |
| `run_pipeline.py` | Оркестратор — `process_scenario()` для одного сценария |
| `run_full_pipeline.py` | Точка входа — все сценарии из шаблона |

## Как запустить

```bash
pip install -r requirements.txt
set ANTHROPIC_API_KEY=sk-ant-...      # Windows cmd
python run_full_pipeline.py
```




