-- depends_on: {{ ref('stg_customers') }}
-- depends_on: {{ ref('int_orders') }}
select range as id, {{ busy(4000) }} from range(9120)
