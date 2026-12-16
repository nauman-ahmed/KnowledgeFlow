# SQL Joins

A join combines rows from two tables using a related column. Imagine `customers` and `orders`, linked by `customer_id`.

## Types

- **INNER JOIN** returns only customers that have at least one order.
- **LEFT JOIN** returns every customer. Those without orders get NULL in the order columns.
- **RIGHT JOIN** is the mirror image and is rarely needed.
- **FULL OUTER JOIN** keeps unmatched rows from both sides.
- **CROSS JOIN** pairs every row with every other row.

## Finding what is missing

To list customers who never ordered, use a LEFT JOIN and keep the rows where the order ID is NULL.

## Common mistakes

Filtering the right-hand table in WHERE after a LEFT JOIN removes the NULL rows and silently turns it into an inner join. Put that condition in the ON clause instead.

Joining on a column with repeated values multiplies rows, which inflates totals such as SUM. An index on the join column usually speeds the query up.
