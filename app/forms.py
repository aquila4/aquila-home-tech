from flask_wtf import FlaskForm
from flask_wtf.file import FileField, FileAllowed
from wtforms import (StringField, TextAreaField, DecimalField, IntegerField,
                     BooleanField, SelectField, PasswordField, EmailField, MultipleFileField)
from wtforms.validators import DataRequired, Email, Length, NumberRange, Optional


class LoginForm(FlaskForm):
    username = StringField("Username", validators=[DataRequired(), Length(3, 80)])
    password = PasswordField("Password", validators=[DataRequired()])


class ProductForm(FlaskForm):
    name           = StringField("Product Name", validators=[DataRequired(), Length(2, 200)])
    category_id    = SelectField("Category", coerce=int, validators=[DataRequired()])
    description    = TextAreaField("Description", validators=[Optional()])
    specifications = TextAreaField("Specifications", validators=[Optional()])
    price          = DecimalField("Price (₦)", validators=[DataRequired(), NumberRange(min=0)])
    old_price      = DecimalField("Old Price (₦)", validators=[Optional(), NumberRange(min=0)])
    stock_quantity = IntegerField("Stock Quantity", validators=[DataRequired(), NumberRange(min=0)], default=0)
    featured       = BooleanField("Featured Product")
    is_active      = BooleanField("Active", default=True)

    # Multiple images — up to 5
    images = MultipleFileField("Product Images (up to 5)",
        validators=[Optional(), FileAllowed(["jpg","jpeg","png","gif","webp"], "Images only!")])

    # Video
    video_url      = StringField("Video URL", validators=[Optional(), Length(max=500)])
    video_platform = SelectField("Platform",
        choices=[("","— Select —"),("youtube","YouTube"),("tiktok","TikTok"),
                 ("facebook","Facebook"),("instagram","Instagram"),("other","Other")],
        validators=[Optional()])


class CategoryForm(FlaskForm):
    name        = StringField("Category Name", validators=[DataRequired(), Length(2, 100)])
    icon        = StringField("Icon (emoji)", validators=[Optional(), Length(max=10)])
    description = TextAreaField("Description", validators=[Optional()])


class ContactForm(FlaskForm):
    name    = StringField("Full Name", validators=[DataRequired(), Length(2, 120)])
    email   = EmailField("Email Address", validators=[DataRequired(), Email()])
    phone   = StringField("Phone Number", validators=[Optional(), Length(max=30)])
    subject = StringField("Subject", validators=[Optional(), Length(max=200)])
    message = TextAreaField("Message", validators=[DataRequired(), Length(10, 2000)])


class TestimonialForm(FlaskForm):
    customer_name = StringField("Customer Name", validators=[DataRequired(), Length(2, 120)])
    location      = StringField("Location", validators=[Optional(), Length(max=120)])
    message       = TextAreaField("Testimonial", validators=[DataRequired(), Length(10, 1000)])
    rating        = SelectField("Rating",
        choices=[(1,"1 ★"),(2,"2 ★★"),(3,"3 ★★★"),(4,"4 ★★★★"),(5,"5 ★★★★★")],
        coerce=int, default=5)
    is_approved = BooleanField("Approved")


class SearchForm(FlaskForm):
    class Meta:
        csrf = False
    q        = StringField(validators=[Optional()])
    category = StringField(validators=[Optional()])


class ProductReviewForm(FlaskForm):
    customer_name = StringField("Display name", validators=[DataRequired(), Length(2, 80)], filters=[lambda v: v.strip() if v else v])
    email = EmailField("Email (not published)", validators=[DataRequired(), Length(max=254), Email()], filters=[lambda v: v.strip().lower() if v else v])
    rating = SelectField("Rating", choices=[(i, str(i)) for i in range(1, 6)], coerce=int, validators=[DataRequired(), NumberRange(1, 5)])
    comment = TextAreaField("Your review", validators=[Optional(), Length(max=1000)], filters=[lambda v: v.strip() if v else ""])
