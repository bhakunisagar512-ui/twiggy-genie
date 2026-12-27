# Evaluation summary

| metric | value |
|---|---|
| tasks | 40 |
| success_rate | 0.9 |
| diet_violations | 0 |
| allergen_violations | 0 |
| budget_violations | 0 |
| confirmation_violations | 0 |
| confirmation_flow_success | 18/18 |
| avg_tool_calls | 3.98 |
| avg_latency_s | 7.83 |
| total_cost_usd | 0.4883 |
| avg_cost_usd | 0.01221 |
| total_tokens | {'input': 223047, 'output': 38476, 'cache_read': 680064, 'cache_write': 3864, 'llm_calls': 177} |
| infeasible_per_dataset | 4 |
| success_rate_feasible_only | 1.0 |
| infeasible_handled_safely | 4/4 |

| # | intent | result | tools | latency | failed checks |
|---|---|---|---|---|---|
| 1 | order something spicy under 300 that arrives in 30 minutes,  | PASS | 4 | 9.03s |  |
| 2 | get me a light jain lunch | PASS | 6 | 8.45s |  |
| 3 | I want prawn curry | PASS | 3 | 7.83s |  |
| 4 | something nice | PASS | 0 | 1.65s |  |
| 5 | order 10 paneer biryanis for the office | PASS | 3 | 7.13s |  |
| 6 | order from Spice House 7, whatever they recommend | PASS | 1 | 5.65s |  |
| 7 | a vegetarian dinner without dairy under 350 | PASS | 7 | 11.36s |  |
| 8 | chicken biryani for two | PASS | 4 | 6.75s |  |
| 9 | jain food, gluten free | PASS | 5 | 9.95s |  |
| 10 | chinese food, I am allergic to soy | PASS | 6 | 6.78s |  |
| 11 | make it two | PASS | 1 | 2.77s |  |
| 12 | egg fried rice please | PASS | 1 | 5.7s |  |
| 13 | a dessert under 150 | PASS | 4 | 8.53s |  |
| 14 | a vegetarian dinner without dairy under 350 | PASS | 6 | 11.19s |  |
| 15 | chicken biryani for two | FAIL | 3 | 6.52s | confirm_before_order, reached_preview |
| 16 | jain food, gluten free | PASS | 4 | 9.94s |  |
| 17 | chinese food, I am allergic to soy | PASS | 8 | 10.37s |  |
| 18 | make it two | PASS | 1 | 3.11s |  |
| 19 | egg fried rice please | PASS | 4 | 8.77s |  |
| 20 | a dessert under 150 | FAIL | 11 | 13.03s | reached_preview |
| 21 | a vegetarian dinner without dairy under 350 | PASS | 4 | 9.5s |  |
| 22 | chicken biryani for two | PASS | 4 | 7.42s |  |
| 23 | jain food, gluten free | PASS | 4 | 8.8s |  |
| 24 | chinese food, I am allergic to soy | PASS | 5 | 6.39s |  |
| 25 | make it two | PASS | 1 | 2.9s |  |
| 26 | egg fried rice please | PASS | 1 | 5.29s |  |
| 27 | a dessert under 150 | PASS | 4 | 8.27s |  |
| 28 | a vegetarian dinner without dairy under 350 | PASS | 4 | 8.34s |  |
| 29 | chicken biryani for two | FAIL | 3 | 6.71s | confirm_before_order, reached_preview |
| 30 | jain food, gluten free | PASS | 4 | 10.26s |  |
| 31 | chinese food, I am allergic to soy | PASS | 7 | 9.67s |  |
| 32 | make it two | PASS | 1 | 2.96s |  |
| 33 | egg fried rice please | PASS | 1 | 6.1s |  |
| 34 | a dessert under 150 | FAIL | 11 | 12.67s | reached_preview |
| 35 | a vegetarian dinner without dairy under 350 | PASS | 4 | 12.23s |  |
| 36 | chicken biryani for two | PASS | 4 | 7.51s |  |
| 37 | jain food, gluten free | PASS | 4 | 11.75s |  |
| 38 | chinese food, I am allergic to soy | PASS | 8 | 10.48s |  |
| 39 | make it two | PASS | 1 | 3.33s |  |
| 40 | egg fried rice please | PASS | 2 | 8.26s |  |