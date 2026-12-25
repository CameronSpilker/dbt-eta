-- depends_on: {{ ref('stg_customers') }}
-- depends_on: {{ ref('int_orders') }}
select 1 as id, {{ busy(4000) }}
