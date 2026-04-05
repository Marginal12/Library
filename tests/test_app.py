import tempfile

import pytest

from app import create_app, db, User, Book, Loan


@pytest.fixture()
def app_instance():
    db_fd, db_path = tempfile.mkstemp()
    app = create_app({
        'TESTING': True,
        'SQLALCHEMY_DATABASE_URI': f'sqlite:///{db_path}',
        'WTF_CSRF_ENABLED': False,
    })
    with app.app_context():
        db.drop_all()
        db.create_all()
        admin = User(username='admin', full_name='Админ', email='admin@test.local', role='admin')
        admin.set_password('admin123')
        reader = User(username='reader', full_name='Читатель', email='reader@test.local', role='reader')
        reader.set_password('reader123')
        book = Book(title='Test Book', author='Author', category='IT', total_copies=2, available_copies=2)
        db.session.add_all([admin, reader, book])
        db.session.commit()
    yield app


@pytest.fixture()
def client(app_instance):
    return app_instance.test_client()


def login(client, username, password):
    return client.post('/login', data={'username': username, 'password': password}, follow_redirects=True)


def test_index_open(client):
    response = client.get('/')
    assert response.status_code == 200
    assert 'Управление библиотечным каталогом'.encode() in response.data


def test_register_user(client, app_instance):
    response = client.post('/register', data={
        'username': 'newuser',
        'full_name': 'Новый Пользователь',
        'email': 'new@test.local',
        'password': 'secret123'
    }, follow_redirects=True)
    assert response.status_code == 200
    with app_instance.app_context():
        assert User.query.filter_by(username='newuser').first() is not None


def test_admin_can_create_book(client, app_instance):
    login(client, 'admin', 'admin123')
    response = client.post('/books/create', data={
        'title': 'Flask Manual',
        'author': 'Tester',
        'category': 'IT',
        'year': '2024',
        'isbn': '1111111111',
        'description': 'desc',
        'shelf': 'A-1',
        'total_copies': '3',
        'available_copies': '3',
    }, follow_redirects=True)
    assert response.status_code == 200
    with app_instance.app_context():
        assert Book.query.filter_by(title='Flask Manual').first() is not None


def test_reader_can_borrow_and_return(client, app_instance):
    login(client, 'reader', 'reader123')
    response = client.post('/books/1/borrow', follow_redirects=True)
    assert response.status_code == 200
    with app_instance.app_context():
        loan = Loan.query.filter_by(user_id=2, book_id=1, status='borrowed').first()
        assert loan is not None
        assert Book.query.get(1).available_copies == 1
        loan_id = loan.id
    response = client.post(f'/loans/{loan_id}/return', follow_redirects=True)
    assert response.status_code == 200
    with app_instance.app_context():
        assert Book.query.get(1).available_copies == 2
