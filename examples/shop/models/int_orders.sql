-- depends_on: {{ ref('stg_orders') }}
-- depends_on: {{ ref('stg_payments') }}
select 1 as id, {{ busy(6000) }}
