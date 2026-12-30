from locust import HttpUser, between, task


class AuthenticationUser(HttpUser):
    wait_time = between(1, 3)

    @task(3)
    def login(self):
        self.client.post(
            "/api/v1/auth/login",
            json={"username": "load-test-student", "password": "invalid-password"},
            name="POST /auth/login",
        )

    @task(1)
    def health(self):
        self.client.get("/health", name="GET /health")
