# Allocate a batch work budget

Background jobs share a fixed budget in each scheduling cycle. A job can use
part of its request rather than blocking the batch. Earlier jobs get first
use of the available units, and processing the same input twice must produce
the same plan. Invalid negative inputs are errors, not credits.

Keep the allocation arithmetic pure. Parsing and displaying the plan belong to
the command-line shell. This example does not enforce budgets across multiple
processes or persist reservations.
