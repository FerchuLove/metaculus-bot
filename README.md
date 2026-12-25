# Forecasting bot

An agentic bot for the Metaculus AI forecasting tournaments. For each open question, one run of Claude searches the web, reads pages and returns a structured forecast; `bot.py` validates it, tracks spending and posts the forecast with its reasoning as a private comment. No human in the loop.

- `python bot.py ejemplos` forecasts the sample questions and posts nothing.
- `python bot.py correr` forecasts the tournaments in `config.json`.
- `python bot.py puntajes` downloads the bot's own scores as CSV.
- `.github/workflows/reloj.yml` starts the bot every half hour; the `ENCENDIDO` repository variable turns both on or off.
- `python probar.py` runs the offline tests against a fake Metaculus and a fake Claude.

Python standard library only, plus the `claude` command line client. The numeric distribution rules follow Metaculus's [template bot](https://github.com/Metaculus/metac-bot-template) (MIT).
