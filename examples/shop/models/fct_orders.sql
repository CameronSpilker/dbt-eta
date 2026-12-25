-- depends_on: {{ ref('int_orders') }}
select range as id, {{ busy(8000) }} from range(48210)
