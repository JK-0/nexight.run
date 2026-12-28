from django import template

register = template.Library()


@register.filter
def status_badge_class(status):
    classes = {
        'pending': 'bg-yellow-100 text-yellow-700',
        'processing': 'bg-blue-100 text-blue-700',
        'completed': 'bg-green-100 text-green-700',
        'error': 'bg-red-100 text-red-700',
        'active': 'bg-green-100 text-green-700',
    }
    return classes.get(status, 'bg-gray-100 text-gray-700')


@register.filter
def dict_get(d, key):
    """Access dict value by key in template: {{ mydict|dict_get:'keyname' }}"""
    if isinstance(d, dict):
        return d.get(key, '')
    return ''
