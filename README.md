# AFFECTS: Affective Workspace Environment

AFFECTS address the issue of increasing productivity and happiness in the workplace. Compared with the office market solutions, AFFECTS offers four main worldwide innovations:
1. It can analyze the user's affective, emotional, and physiological (AFFECT) states.
2. It can adapt to a work environment in real-time to achieve comfortable and productive work conditions.
3. And its ability to control the user's AFFECTS states.
4. It can use anomalies detection system for cybersecurity
This environment improves a person's productivity, happiness, well-being and IoT/building cybersecurity.

## System Overview

This repository contains the core software complex designed to dynamically monitor, evaluate, and modulate human emotional states. The system processes multimodal biometric data streams, applies advanced statistical modeling, and provides real-time audiovisual and environmental feedback to support the user.

## Key Features

* **Multimodal Data Processing:** Synchronous capture and continuous analysis of facial expressions and voice parameters.
* **Real-Time Statistical Modeling:** Applies LASSO regression models to continuously identify variables with the most significant impact on target emotional fluctuations.
* **Dynamic Feedback Loops:** Automatically selects and deploys targeted multimedia stimuli (music, video clips, or news) and adjusts physical workspace elements (such as ambient lighting via Art-Net/DMX) based on real-time emotional trends.
* **Automated Analytics & Reporting:** Generates comprehensive post-session data visualizations, including trend dynamics and radar charts, which are compiled into automated PDF reports.

## Architecture Highlights

The software operates on a Python-based infrastructure, integrating the following core components:
* **Time-Series Engine:** Utilizes InfluxDB for high-frequency biometric data aggregation.
* **Relational Database:** Leverages local SQLite structures for metadata, configurations, and multimedia libraries.
* **User Interface:** A custom GUI handles user profiling, configuration, and displays real-time regression statistics.
* **External APIs & Protocols:** Communicates with external sources for dynamic content retrieval and utilizes standard lighting protocols for environmental control.

## Contact

For academic inquiries, collaboration opportunities, or project information, please contact info.emotions.mood@gmail.com.