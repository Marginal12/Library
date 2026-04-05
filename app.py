from datetime import datetime
from functools import wraps
from pathlib import Path

from flask import Flask, flash, redirect, render_template, request, url_for
from flask_login import LoginManager, UserMixin, current_user, login_required, login_user, logout_user
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import or_
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / 'library.db'

db = SQLAlchemy()
login_manager = LoginManager()
login_manager.login_view = 'login'
login_manager.login_message = 'Сначала выполните вход в систему.'
login_manager.login_message_category = 'warning'


class User(UserMixin, db.Model):
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    full_name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default='reader')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    loans = db.relationship('Loan', back_populates='user', cascade='all, delete-orphan')

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)


class Book(db.Model):
    __tablename__ = 'books'

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    author = db.Column(db.String(120), nullable=False)
    category = db.Column(db.String(80), nullable=False)
    year = db.Column(db.Integer)
    isbn = db.Column(db.String(32), unique=True, nullable=True)
    description = db.Column(db.Text)
    shelf = db.Column(db.String(20))
    total_copies = db.Column(db.Integer, nullable=False, default=1)
    available_copies = db.Column(db.Integer, nullable=False, default=1)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    loans = db.relationship('Loan', back_populates='book', cascade='all, delete-orphan')


class Loan(db.Model):
    __tablename__ = 'loans'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    book_id = db.Column(db.Integer, db.ForeignKey('books.id'), nullable=False)
    status = db.Column(db.String(20), nullable=False, default='borrowed')
    borrowed_at = db.Column(db.DateTime, default=datetime.utcnow)
    returned_at = db.Column(db.DateTime)

    user = db.relationship('User', back_populates='loans')
    book = db.relationship('Book', back_populates='loans')


@login_manager.user_loader
def load_user(user_id: str):
    return db.session.get(User, int(user_id))


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY='course-project-secret-key',
        SQLALCHEMY_DATABASE_URI=f'sqlite:///{DB_PATH}',
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
    )

    if test_config:
        app.config.update(test_config)

    db.init_app(app)
    login_manager.init_app(app)

    with app.app_context():
        db.create_all()
        seed_data()

    register_routes(app)
    return app


def seed_data() -> None:
    if User.query.count() == 0:
        admin = User(username='admin', full_name='Системный администратор', email='admin@library.local', role='admin')
        admin.set_password('admin123')

        reader = User(username='reader', full_name='Тестовый читатель', email='reader@library.local', role='reader')
        reader.set_password('reader123')

        db.session.add_all([admin, reader])

    if Book.query.count() == 0:
        books = [
            Book(title='Мастер и Маргарита', author='Михаил Булгаков', category='Роман', year=1967,
                 isbn='9785171183660', shelf='A-01', total_copies=3, available_copies=3,
                 description='Классическое произведение русской литературы.'),
            Book(title='Чистый код', author='Роберт Мартин', category='IT', year=2008,
                 isbn='9785496004879', shelf='B-03', total_copies=2, available_copies=2,
                 description='Практические рекомендации по написанию качественного кода.'),
            Book(title='Гарри Поттер и философский камень', author='Дж. К. Роулинг', category='Фэнтези', year=1997,
                 isbn='9785389074354', shelf='C-07', total_copies=4, available_copies=4,
                 description='Первая часть популярной серии о юном волшебнике.'),
            Book(title='Алгоритмы: построение и анализ', author='Томас Кормен', category='Учебная литература', year=2009,
                 isbn='9785845917942', shelf='B-10', total_copies=1, available_copies=1,
                 description='Известный учебник по алгоритмам и структурам данных.'),
        ]
        db.session.add_all(books)

    db.session.commit()


def admin_required(view_func):
    @wraps(view_func)
    def wrapper(*args, **kwargs):
        if not current_user.is_authenticated or current_user.role != 'admin':
            flash('Доступ разрешён только администратору.', 'danger')
            return redirect(url_for('index'))
        return view_func(*args, **kwargs)
    return wrapper


def clamp_copies(total_value: str, available_value: str) -> tuple[int, int]:
    try:
        total = max(int(total_value), 1)
    except (TypeError, ValueError):
        total = 1
    try:
        available = int(available_value)
    except (TypeError, ValueError):
        available = total
    available = max(0, min(available, total))
    return total, available


def register_routes(app: Flask) -> None:
    @app.route('/')
    def index():
        search = request.args.get('search', '').strip()
        category = request.args.get('category', '').strip()
        sort = request.args.get('sort', 'title')
        status = request.args.get('status', '').strip()

        query = Book.query
        if search:
            pattern = f'%{search}%'
            query = query.filter(or_(Book.title.ilike(pattern), Book.author.ilike(pattern), Book.isbn.ilike(pattern)))
        if category:
            query = query.filter(Book.category == category)
        if status == 'available':
            query = query.filter(Book.available_copies > 0)
        elif status == 'unavailable':
            query = query.filter(Book.available_copies == 0)

        if sort == 'year_desc':
            query = query.order_by(Book.year.desc())
        elif sort == 'author':
            query = query.order_by(Book.author.asc())
        else:
            query = query.order_by(Book.title.asc())

        books = query.all()
        categories = db.session.query(Book.category).distinct().order_by(Book.category.asc()).all()
        stats = {
            'books': Book.query.count(),
            'copies': db.session.query(db.func.coalesce(db.func.sum(Book.total_copies), 0)).scalar(),
            'available': db.session.query(db.func.coalesce(db.func.sum(Book.available_copies), 0)).scalar(),
            'active_loans': Loan.query.filter_by(status='borrowed').count(),
        }
        return render_template('index.html', books=books, categories=categories, stats=stats)

    @app.route('/register', methods=['GET', 'POST'])
    def register():
        if request.method == 'POST':
            username = request.form.get('username', '').strip()
            full_name = request.form.get('full_name', '').strip()
            email = request.form.get('email', '').strip().lower()
            password = request.form.get('password', '')

            if not all([username, full_name, email, password]):
                flash('Заполните все обязательные поля.', 'warning')
                return render_template('register.html')
            if User.query.filter(or_(User.username == username, User.email == email)).first():
                flash('Пользователь с таким логином или email уже существует.', 'danger')
                return render_template('register.html')

            user = User(username=username, full_name=full_name, email=email, role='reader')
            user.set_password(password)
            db.session.add(user)
            db.session.commit()
            flash('Регистрация выполнена. Теперь можно войти.', 'success')
            return redirect(url_for('login'))
        return render_template('register.html')

    @app.route('/login', methods=['GET', 'POST'])
    def login():
        if request.method == 'POST':
            username = request.form.get('username', '').strip()
            password = request.form.get('password', '')
            user = User.query.filter_by(username=username).first()
            if user and user.check_password(password):
                login_user(user)
                flash('Вы успешно вошли в систему.', 'success')
                return redirect(url_for('index'))
            flash('Неверный логин или пароль.', 'danger')
        return render_template('login.html')

    @app.route('/logout')
    @login_required
    def logout():
        logout_user()
        flash('Вы вышли из системы.', 'info')
        return redirect(url_for('index'))

    @app.route('/books/<int:book_id>')
    def book_detail(book_id: int):
        book = db.session.get(Book, book_id)
        if not book:
            flash('Книга не найдена.', 'danger')
            return redirect(url_for('index'))
        active_loans = Loan.query.filter_by(book_id=book_id, status='borrowed').all()
        return render_template('book_detail.html', book=book, active_loans=active_loans)

    @app.route('/books/create', methods=['GET', 'POST'])
    @login_required
    @admin_required
    def create_book():
        if request.method == 'POST':
            title = request.form.get('title', '').strip()
            author = request.form.get('author', '').strip()
            category = request.form.get('category', '').strip()
            year_raw = request.form.get('year', '').strip()
            isbn = request.form.get('isbn', '').strip() or None
            description = request.form.get('description', '').strip()
            shelf = request.form.get('shelf', '').strip()
            total_copies, available_copies = clamp_copies(request.form.get('total_copies'), request.form.get('available_copies'))

            if not title or not author or not category:
                flash('Поля «Название», «Автор» и «Категория» обязательны.', 'warning')
                return render_template('book_form.html', book=None)

            year = int(year_raw) if year_raw.isdigit() else None
            book = Book(title=title, author=author, category=category, year=year, isbn=isbn,
                        description=description, shelf=shelf, total_copies=total_copies,
                        available_copies=available_copies)
            db.session.add(book)
            db.session.commit()
            flash('Книга добавлена в каталог.', 'success')
            return redirect(url_for('index'))
        return render_template('book_form.html', book=None)

    @app.route('/books/<int:book_id>/edit', methods=['GET', 'POST'])
    @login_required
    @admin_required
    def edit_book(book_id: int):
        book = db.session.get(Book, book_id)
        if not book:
            flash('Книга не найдена.', 'danger')
            return redirect(url_for('index'))

        if request.method == 'POST':
            book.title = request.form.get('title', '').strip()
            book.author = request.form.get('author', '').strip()
            book.category = request.form.get('category', '').strip()
            year_raw = request.form.get('year', '').strip()
            book.year = int(year_raw) if year_raw.isdigit() else None
            book.isbn = request.form.get('isbn', '').strip() or None
            book.description = request.form.get('description', '').strip()
            book.shelf = request.form.get('shelf', '').strip()
            total_copies, available_copies = clamp_copies(request.form.get('total_copies'), request.form.get('available_copies'))
            book.total_copies = total_copies
            book.available_copies = available_copies
            db.session.commit()
            flash('Данные книги обновлены.', 'success')
            return redirect(url_for('book_detail', book_id=book.id))
        return render_template('book_form.html', book=book)

    @app.route('/books/<int:book_id>/delete', methods=['POST'])
    @login_required
    @admin_required
    def delete_book(book_id: int):
        book = db.session.get(Book, book_id)
        if not book:
            flash('Книга не найдена.', 'danger')
            return redirect(url_for('index'))
        db.session.delete(book)
        db.session.commit()
        flash('Книга удалена из каталога.', 'info')
        return redirect(url_for('index'))

    @app.route('/books/<int:book_id>/borrow', methods=['POST'])
    @login_required
    def borrow_book(book_id: int):
        book = db.session.get(Book, book_id)
        if not book:
            flash('Книга не найдена.', 'danger')
            return redirect(url_for('index'))
        if book.available_copies <= 0:
            flash('Нет свободных экземпляров для выдачи.', 'warning')
            return redirect(url_for('book_detail', book_id=book_id))

        existing_loan = Loan.query.filter_by(user_id=current_user.id, book_id=book_id, status='borrowed').first()
        if existing_loan:
            flash('У вас уже есть активная выдача этой книги.', 'warning')
            return redirect(url_for('book_detail', book_id=book_id))

        loan = Loan(user_id=current_user.id, book_id=book_id)
        book.available_copies -= 1
        db.session.add(loan)
        db.session.commit()
        flash('Книга выдана читателю.', 'success')
        return redirect(url_for('my_loans'))

    @app.route('/loans')
    @login_required
    def my_loans():
        if current_user.role == 'admin':
            loans = Loan.query.order_by(Loan.borrowed_at.desc()).all()
        else:
            loans = Loan.query.filter_by(user_id=current_user.id).order_by(Loan.borrowed_at.desc()).all()
        return render_template('loans.html', loans=loans)

    @app.route('/loans/<int:loan_id>/return', methods=['POST'])
    @login_required
    def return_book(loan_id: int):
        loan = db.session.get(Loan, loan_id)
        if not loan:
            flash('Запись выдачи не найдена.', 'danger')
            return redirect(url_for('my_loans'))
        if current_user.role != 'admin' and loan.user_id != current_user.id:
            flash('Вы не можете изменить чужую выдачу.', 'danger')
            return redirect(url_for('my_loans'))
        if loan.status == 'returned':
            flash('Книга уже возвращена ранее.', 'info')
            return redirect(url_for('my_loans'))

        loan.status = 'returned'
        loan.returned_at = datetime.utcnow()
        loan.book.available_copies += 1
        db.session.commit()
        flash('Книга успешно возвращена.', 'success')
        return redirect(url_for('my_loans'))

    @app.route('/users')
    @login_required
    @admin_required
    def users():
        users_list = User.query.order_by(User.created_at.desc()).all()
        return render_template('users.html', users=users_list)


app = create_app()

if __name__ == '__main__':
    app.run(debug=True)
