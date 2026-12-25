-- depends_on: {{ ref('stg_orders') }}
-- depends_on: {{ ref('stg_payments') }}
select range as id, {{ busy(6000) }} from range(48210)
