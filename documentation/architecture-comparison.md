# Activity 7 — Monolithic and Microservices Architecture Comparison

| Criteria | Monolithic architecture | Microservices architecture |
|---|---|---|
| Structure | One integrated application | Application is divided into independent services |
| Deployment | Deploy the application as one unit | Services can be deployed independently |
| Scaling | Often scale the application as a whole | Scale selected services |
| Fault isolation | A failure may affect more of the application | Failures can be isolated when designed well |
| Development complexity | Often simpler to start | More distributed-system complexity |
| Technology flexibility | Usually more uniform | Services can use different technologies |

## Recommendation
For a growing Online Food Ordering System, I would choose **microservices architecture** because user accounts, restaurants, menus, orders, payments and delivery have separate business responsibilities. Each service can be deployed and scaled independently as demand increases. However, microservices introduce additional communication and operational complexity, so a small initial version could reasonably begin as a monolithic application.

## Summary
A monolithic architecture is simpler to develop and deploy initially because all features are integrated into one application. Microservices provide independent deployment, scaling and better fault isolation, but require more careful management of service communication and operations.
