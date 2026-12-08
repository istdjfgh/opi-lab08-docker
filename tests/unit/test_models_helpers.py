"""Unit тести допоміжних функцій models.py, які не потребують Flask-контексту."""
import re
import sqlite3
from contextlib import closing

import pytest

import models

pytestmark = pytest.mark.unit


def make_row(**values):
    """Справжній sqlite3.Row у пам'яті — такий самий тип, який повертає база."""
    columns = ', '.join(f'? AS {name}' for name in values)
    with closing(sqlite3.connect(':memory:')) as conn:  # з'єднання закривається одразу
        conn.row_factory = sqlite3.Row
        return conn.execute(f'SELECT {columns}', list(values.values())).fetchone()


@pytest.mark.parametrize('stored, expected', [(1, True), (0, False)])
def test_row_to_dict_turns_in_stock_into_bool(stored, expected):
    # Arrange
    row = make_row(id=1, name='Доббль', in_stock=stored)
    # Act
    result = models.row_to_dict(row)
    # Assert
    assert result == {'id': 1, 'name': 'Доббль', 'in_stock': expected}
    assert type(result['in_stock']) is bool


def test_now_returns_database_timestamp_format():
    # Act
    stamp = models.now()
    # Assert
    assert re.fullmatch(r'\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}', stamp)


def test_sort_options_contain_only_safe_sql_fragments():
    # Assert: значення з запиту ніколи не потрапляє в SQL — лише ці фрагменти з білого списку
    allowed = re.compile(r'^[a-z_]+( COLLATE NOCASE)? (ASC|DESC)(, [a-z_]+ (ASC|DESC))?$')
    for key, fragment in models.SORT_OPTIONS.items():
        assert allowed.match(fragment), key


def test_categories_have_no_duplicates():
    assert len(models.CATEGORIES) == len(set(models.CATEGORIES))
