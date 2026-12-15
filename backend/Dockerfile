FROM python:3.12.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY main.py providers.py config.py context.py schemas.py service.py database.py errors.py catalog.py memory.py facts.py memory_api.py emotions.py life.py social.py social.json news.py news.json emotion_rules.json ./
COPY characters characters
COPY adaptation.py adaptation.json explanations.py semantic.py ./
COPY migrations migrations
CMD ["python","-m","uvicorn","main:create_app","--factory","--host","0.0.0.0"]
