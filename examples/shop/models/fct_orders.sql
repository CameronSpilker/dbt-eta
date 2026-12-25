-- depends_on: {{ ref('int_orders') }}
select 1 as id, {{ busy(8000) }}
