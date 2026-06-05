# Project Delta — Enterprise E-Commerce Rate-Limiting Shield

An asynchronous, self-contained cloud threat mitigation engine developed during the **"Build Beyond Limits" Hackathon** at the Amazon HYD13 campus, powered by **Valkey** and hosted by **React Hyderabad**.

Project Delta acts as a high-throughput network shield, isolating malicious scalper bot patterns and preserving transactional data integrity during volatile e-commerce flash sale traffic spikes. 

---

## 🏗️ Technical Architecture & Core Engine

The application splits computational workloads across an **Asynchronous ASGI FastAPI application server** and a lightweight, self-contained **In-Memory Core Emulator Engine** that precisely mirrors native enterprise Valkey primitive signatures.
