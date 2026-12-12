# Activity 6 — API Gateway and Microservices Best Practices

## What is an API Gateway?
An API Gateway provides a single entry point between a client application and the backend microservices. Instead of calling each service directly, the client sends its request to the gateway.

## Main responsibilities
1. **Single entry point:** Provides one common endpoint for clients such as a browser or mobile application.
2. **Request routing:** Sends each request to the appropriate service.
3. **Authentication:** Can check whether a user is allowed to access an endpoint.
4. **Rate limiting:** Can limit repeated requests to protect backend services.
5. **Response handling:** Can pass service responses back to the client.

## Example
When a customer selects **Place Order**, the request reaches the API Gateway. The gateway routes it to the Order Service. The Order Service can coordinate with the Cart and Payment services as required and return the order result through the gateway.

## Five microservices best practices
1. **Single responsibility:** Each service should focus on one business capability, such as users, payments or delivery.
2. **Loose coupling:** Services should depend on one another as little as possible and communicate through well-defined APIs or messages.
3. **Independent deployment:** A service should be deployable without requiring the entire application to be redeployed.
4. **Fault isolation:** A failure in one service should not unnecessarily bring down the other services. Use suitable timeouts and failure-handling mechanisms.
5. **Independent scaling:** Scale only the services that need additional capacity, rather than scaling the entire application.

## Conclusion
The API Gateway simplifies client communication by routing requests to the correct service. Following these five practices makes a microservices-based application easier to maintain, deploy and scale.
