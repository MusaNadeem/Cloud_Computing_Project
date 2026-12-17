# Economic and revenue model validation

This document revisits the economic model of Assignment 2 using the prototype's measurements
(Deliverable 3, section 3.5).

**The main customer claim does not hold.** Assignment 2 estimated that PredictScale would cost a customer 9.9 %
less than a reactive autoscaler. With measured usage it costs 10.4 % more. It is still 76.4 % cheaper than a fixed
reserve sized for the peak. The provider still breaks even at 33 customers, but only if customers buy it for
reliability and not to save money over a reactive autoscaler.

## What was measured and what was not

* **Measured:** pod-hours and failed requests on the local prototype, over a 5.5-hour simulated surge day.
* **Calculated:** monthly costs, by pricing those pod-hours with the AWS list prices in Assignment 2, Appendix A.
  The prototype runs on a laptop, so no cloud bill exists.
* **Not measured:** anything about the provider's business. Customer numbers, staff time and the provider's
  infrastructure are still Assignment 2 estimates.

Customer figures and the break-even come from `python -m analysis.cost`, which also lists every assumption. The
"reference workload" is the Assignment 2 customer: 300 to 6,000 requests per second and 25,000 users. The prototype
runs at 3 % of that demand, and its pod counts are scaled up linearly.

## Initial estimate and updated value

| Item | Assignment 2 | Updated | Why it changed |
|---|---:|---:|---|
| Predictive pod-hours per month | 13,009 | 18,304 | The estimate let predictive run pods at 75 % load. In the prototype the HPA still aims for 50 % and keeps more pods. |
| Reactive pod-hours per month | 17,199 | 17,897 | Close. Surge windows are now measured. |
| Predictive customer cost per month | $572.14 | $726.98 | More node-hours, for the reason above. |
| Reactive customer cost per month | $635.04 | $658.54 | Slightly more node-hours. |
| Fixed reserve cost per month | $2,876.20 | $3,086.44 | The reserve is 11 prototype pods, which scale to 43 nodes. Assignment 2 used 40. |
| Predictive saving against reactive | 9.9 % | -10.4 % | Predictive no longer uses fewer nodes, and the customer still pays for the service. |
| Predictive saving against fixed reserve | 80.1 % | 76.4 % | Predictive costs more than estimated. |
| Predictive cost per million requests | $0.18 | $0.23 | Follows the monthly cost. |
| Break-even | 33 customers | 33 customers | Recomputed from the same inputs. The prototype gives no new data on them. |

The target of at least 10 % lower cost than reactive (NFR5) is **not met**.

## Customer view

Monthly cost for the reference workload, scaling-related costs only:

| | Fixed reserve | Reactive | Predictive | On-premises |
|---|---:|---:|---:|---:|
| Worker nodes | $3,013.44 | $585.54 | $597.97 | – |
| Kubernetes control plane | $73.00 | $73.00 | $73.00 | – |
| PredictScale fee and agent | – | – | $56.01 | – |
| **Total** | **$3,086.44** | **$658.54** | **$726.98** | **$1,480.00** |
| Per million requests | $1.00 | $0.21 | $0.23 | $0.48 |
| Per user (25,000) | $0.123 | $0.026 | $0.029 | $0.059 |
| Failed requests on the surge day | 0 % | 0.81 % | 0 % | not measured |

On-premises figures are the Assignment 2 estimate. The fixed reserve was run once, the other two policies three
times each.

**What the customer gets.** Compared with a reactive autoscaler, predictive costs $68.44 more per month and removed
the failed requests on the forecast surge. We have not put a money value on those failures, so we cannot say whether
this pays off; it depends on what a failed request costs the customer. Compared with a fixed reserve, it saves
$2,359.46 per month with no failures in either case, which covers the estimated $600 onboarding cost in the first
month.

**Why a lower fee would not fix it.** Even with no fee and no agent cost, predictive uses $12.43 more in nodes than
reactive. A saving would need the HPA to run pods at a higher load between surges, which we have not tested.

### Cost at low and peak demand

Worker-node cost for the reference workload:

| Demand | Fixed reserve | Reactive | Predictive |
|---|---:|---:|---:|
| Low (300 req/s), per hour | $4.128 | $0.192 | $0.192 |
| Normal (1,600 req/s), per hour | $4.128 | $1.147 | $1.152 |
| Peak (6,000 req/s), per hour | $4.128 | $3.292 | $3.335 |
| Low, per million requests | $3.822 | $0.178 | $0.178 |
| Peak, per million requests | $0.191 | $0.152 | $0.154 |

The fixed reserve costs the same at all times, so each request is about 20 times more expensive at low demand than at
peak. With either autoscaler the cost follows demand. Low demand was not measured: both autoscalers are assumed to
run on the two-node minimum.

### At prototype scale

A customer as small as the prototype (3 % of the reference demand) would fit on the two-node minimum under every
policy. Nodes and control plane would cost $213.16 per month each time, and predictive would add $26.01 for the
Starter plan and agent. **Autoscaling saves nothing at this size**, so PredictScale only suits larger workloads.

## Provider view

### Operating cost

Monthly cost from Assignment 2, table 33, grouped by type:

| | 20 customers | 60 customers | 120 customers |
|---|---:|---:|---:|
| Compute (Kubernetes and nodes) | $283.24 | $283.24 | $423.40 |
| Database and storage | $58.41 | $72.59 | $100.76 |
| Network | $90.40 | $96.07 | $113.25 |
| Logs and security | $33.00 | $39.00 | $48.00 |
| Card fees | $28.60 | $88.39 | $190.34 |
| Staff | $900.00 | $1,500.00 | $2,400.00 |
| **Total** | **$1,393.64** | **$2,079.29** | **$3,275.75** |

Staff is the largest cost at every size (65 % to 73 %), and it is an assumption. Infrastructure matters much less, so
errors in the cloud prices would change the result only a little.

### Pricing and revenue

| Plan | Monthly fee | Included pod-hours | Customers (of 60) |
|---|---:|---:|---:|
| Starter | $19 | 3,650 | 33 |
| Pro | $49 | 21,900 | 21 |
| Enterprise | $199 | – | 6 |

| | 20 customers | 60 customers | 120 customers |
|---|---:|---:|---:|
| Revenue | $953.33 | $2,946.36 | $6,344.67 |
| Operating cost | $1,393.64 | $2,079.29 | $3,275.75 |
| **Profit** | **-$440.31** | **$867.07** | **$3,068.92** |

Revenue at 20 and 120 customers is worked back from the 3 % card fee in table 33. Usage per customer differs between
the three cases, as in Assignment 2.

The measured usage does not change revenue. The reference customer needs 18,304 pod-hours a month, not the 13,000
assumed, but this is still inside the Pro allowance. There is less room to grow: usage can rise by about 20 % before
the customer pays extra.

### Break-even and payback

* **Break-even is 33 customers**, the same as in Assignment 2.
* **It is sensitive to revenue.** If each customer paid 25 % less on average, for example through discounts,
  break-even would rise to 53 customers.
* **Payback of the $23,980 initial investment** would take about 28 months at a steady 60 customers, or about 8 months
  at 120. The time needed to reach those numbers is not included.

The larger risk is demand. Assignment 2 expected customers to save money compared with the free autoscaler built into
Kubernetes, and our results do not support that. Customers with predictable surges who now keep a fixed reserve are the
clearest market. We have no data on how many there are.

## Limitations

* The month is built from one type of surge day, with 8 surges, and the same prices and demand levels as Assignment 2.
* Scaling from the prototype to the reference workload is assumed to be linear and was not tested.
* Traffic is synthetic and time is compressed 12x. See [results.md](results.md) for the effect on the measurements.
* The prototype does not record how much CPU and memory PredictScale itself uses, so the agent cost is still the
  Assignment 2 estimate.
