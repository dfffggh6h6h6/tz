# Notes API — DevOps Test Task

Простий REST API сервіс нотаток на **FastAPI + SQLite**, запакований у multi-stage Docker-контейнер (non-root), розгорнутий у локальному Kubernetes (`kind`) через **Kustomize**, із налаштованим **CI/CD у GitHub Actions** (GHCR) та моніторингом (**Prometheus + Grafana**).

## Структура репозиторію

```text
.
├── .github/workflows/ci.yml        # CI/CD: ruff -> pytest -> build & push у GHCR (commit SHA)
├── app/
│   ├── __init__.py
│   ├── main.py                     # FastAPI-застосунок, SQLite (WAL), метрики prometheus_client
│   └── test_main.py                # Автотести на pytest
├── k8s/
│   ├── app/                        # Kustomize-маніфести застосунку (Deployment, Service, ConfigMap, Secret, PVC)
│   └── monitoring/                 # Kustomize-маніфести Prometheus та Grafana + JSON-дашборд
│       └── dashboards/
│           └── notes-api-dashboard.json
├── broken-manifest/                # Розбір помилок і виправлений маніфест із тестового завдання
│   ├── analysis.md
│   └── fixed-manifest.yaml
├── Dockerfile                      # Multi-stage build, запуск від non-root (appuser)
├── docker-compose.yml              # Локальний запуск застосунку
├── requirements.txt
└── requirements-dev.txt
```

---

## 1. Локальний запуск (Docker Compose)

### Запуск сервісу
```bash
docker compose up --build -d
```

### Перевірка роботи
```bash
# Перевірка, що контейнер працює не від root
docker exec notes-api id

# Healthcheck
curl http://localhost:8080/healthz

# Створення та отримання нотаток
curl -X POST http://localhost:8080/notes \
  -H "Content-Type: application/json" \
  -d '{"title":"Demo","content":"Hello from Docker"}'

curl http://localhost:8080/notes

# Метрики Prometheus
curl http://localhost:8080/metrics
```
Також доступний інтерактивний Swagger UI: `http://localhost:8080/docs`.

### Зупинка
```bash
docker compose down
```

---

## 2. Розгортання в Kubernetes (`kind`) та моніторинг

### Передумови
* Увімкнений локальний Kubernetes-кластер (наприклад, `kind` у Docker Desktop) і налаштований `kubectl`.
* Перевірка кластера: `kubectl get nodes`.

### Запуск застосунку (2 репліки)
```bash
kubectl apply -k k8s/app/
kubectl get pods,svc
```

### Запуск Prometheus і Grafana
```bash
kubectl apply -k k8s/monitoring/
kubectl get pods,svc
```

### Доступ до сервісів (port-forward)
Відкрийте у трьох окремих терміналах:
```bash
kubectl port-forward svc/notes-api 8081:80
kubectl port-forward svc/prometheus 9090:9090
kubectl port-forward svc/grafana 3000:3000
```

* **Notes API:** `http://localhost:8081/docs`
* **Prometheus:** `http://localhost:9090/targets` — у джобі `notes-api-pods` обидві репліки мають бути у статусі `UP`.
* **Grafana:** `http://localhost:3000` (логін/пароль: `admin` / `admin`) → **Dashboards → Notes API Monitoring**.

### Генерація тестового трафіку (включно з 5xx)
Для перевірки графіків RPS, частки помилок `5xx` та часу відповіді в Grafana:
```powershell
# PowerShell
1..20 | ForEach-Object { curl.exe -s http://localhost:8081/notes | Out-Null }
1..5  | ForEach-Object { curl.exe -s http://localhost:8081/simulate-error | Out-Null }
```

---

## 3. CI/CD (GitHub Actions)

Пайплайн описаний у `.github/workflows/ci.yml` і запускається автоматично на кожен `push` у гілку `main`:
1. **Lint & Test:** встановлює `requirements-dev.txt`, запускає лінтер `ruff check .` та автотести `python -m pytest -v`.
2. **Build & Push:** після успішних тестів збирає multi-stage Docker-образ із кешуванням шарів у GitHub Actions, тегує його поточним `${{ github.sha }}` (та `latest`) і пушить у **GitHub Container Registry (`ghcr.io`)**.

Локальний запуск перевірок перед комітом:
```bash
pip install -r requirements-dev.txt
ruff check .
python -m pytest -v
```

---

## 4. Що б я покращив, маючи більше часу

* **Заміна SQLite на PostgreSQL:** SQLite не призначений для горизонтального масштабування на кількох нодах. У продакшені варто винести БД у керований PostgreSQL (RDS / Cloud SQL) або оператор (`CloudNativePG`) із регулярними бекапами та міграціями (Alembic).
* **Керування секретами:** зараз у `k8s/app/secret.yaml` використовується демонстраційна заглушка. У продакшені секрети не можна зберігати в Git — потрібно підключити **External Secrets Operator** (із HashiCorp Vault / AWS Secrets Manager) або **Sealed Secrets / SOPS**.
* **GitOps і розділення репозиторіїв:** винести інфраструктурний стек (Prometheus, Grafana, Ingress) в окремий GitOps-репозиторій під керуванням **ArgoCD** або **Flux**, а в CI автоматично оновлювати тег образу (commit SHA) у маніфестах застосунку.
* **Мережева безпека та доступ:** додати `Ingress` із TLS-сертифікатами (`cert-manager`), `NetworkPolicy` для обмеження трафіку між подами та `PodDisruptionBudget` / `HorizontalPodAutoscaler` (HPA).
* **Алертинг і логи:** налаштувати **Alertmanager** (сповіщення в Slack/Telegram при зростанні `5xx` або деградації latency), а також централізований збір структурованих JSON-логів (Loki + Promtail).