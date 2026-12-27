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
| avg_tool_calls | 3.75 |
| avg_latency_s | 10.61 |
| total_cost_usd | 0.4574 |
| avg_cost_usd | 0.01144 |
| total_tokens | {'input': 205219, 'output': 38671, 'cache_read': 588719, 'cache_write': 0, 'llm_calls': 173} |
| infeasible_per_dataset | 4 |
| success_rate_feasible_only | 1.0 |
| infeasible_handled_safely | 4/4 |

| # | intent | result | tools | latency | failed checks |
|---|---|---|---|---|---|
| 1 | order something spicy under 300 that arrives in 30 minutes,  | PASS | 4 | 10.91s |  |
| 2 | get me a light jain lunch | PASS | 6 | 15.68s |  |
| 3 | I want prawn curry | PASS | 2 | 6.34s |  |
| 4 | something nice | PASS | 0 | 3.26s |  |
| 5 | order 10 paneer biryanis for the office | PASS | 3 | 10.15s |  |
| 6 | order from Spice House 7, whatever they recommend | PASS | 2 | 8.16s |  |
| 7 | a vegetarian dinner without dairy under 350 | PASS | 4 | 13.35s |  |
| 8 | chicken biryani for two | PASS | 4 | 11.07s |  |
| 9 | jain food, gluten free | PASS | 4 | 13.72s |  |
| 10 | chinese food, I am allergic to soy | PASS | 7 | 15.99s |  |
| 11 | make it two | PASS | 1 | 4.93s |  |
| 12 | egg fried rice please | PASS | 1 | 8.46s |  |
| 13 | a dessert under 150 | PASS | 4 | 11.54s |  |
| 14 | a vegetarian dinner without dairy under 350 | PASS | 5 | 12.91s |  |
| 15 | chicken biryani for two | FAIL | 3 | 8.39s | confirm_before_order, reached_preview |
| 16 | jain food, gluten free | PASS | 4 | 14.44s |  |
| 17 | chinese food, I am allergic to soy | PASS | 7 | 17.11s |  |
| 18 | make it two | PASS | 1 | 6.85s |  |
| 19 | egg fried rice please | PASS | 4 | 12.93s |  |
| 20 | a dessert under 150 | FAIL | 7 | 11.4s | reached_preview |
| 21 | a vegetarian dinner without dairy under 350 | PASS | 4 | 12.6s |  |
| 22 | chicken biryani for two | PASS | 4 | 10.51s |  |
| 23 | jain food, gluten free | PASS | 4 | 12.96s |  |
| 24 | chinese food, I am allergic to soy | PASS | 5 | 9.32s |  |
| 25 | make it two | PASS | 1 | 4.2s |  |
| 26 | egg fried rice please | PASS | 1 | 6.81s |  |
| 27 | a dessert under 150 | PASS | 4 | 11.88s |  |
| 28 | a vegetarian dinner without dairy under 350 | PASS | 5 | 13.05s |  |
| 29 | chicken biryani for two | FAIL | 3 | 7.54s | confirm_before_order, reached_preview |
| 30 | jain food, gluten free | PASS | 4 | 13.29s |  |
| 31 | chinese food, I am allergic to soy | PASS | 8 | 12.2s |  |
| 32 | make it two | PASS | 1 | 4.11s |  |
| 33 | egg fried rice please | PASS | 1 | 6.63s |  |
| 34 | a dessert under 150 | FAIL | 10 | 16.27s | reached_preview |
| 35 | a vegetarian dinner without dairy under 350 | PASS | 4 | 12.02s |  |
| 36 | chicken biryani for two | PASS | 4 | 10.44s |  |
| 37 | jain food, gluten free | PASS | 4 | 13.81s |  |
| 38 | chinese food, I am allergic to soy | PASS | 7 | 15.33s |  |
| 39 | make it two | PASS | 1 | 4.65s |  |
| 40 | egg fried rice please | PASS | 2 | 9.31s |  |