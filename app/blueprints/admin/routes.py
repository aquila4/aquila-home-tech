from slugify import slugify
from flask import render_template, redirect, url_for, flash, request
from flask_login import login_user, logout_user, login_required, current_user
from app import db
from app.blueprints.admin import admin_bp
from app.models import AdminUser, Product, ProductImage, Category, Inquiry, Testimonial, ProductReview
from app.forms import LoginForm, ProductForm, CategoryForm, TestimonialForm
from app.utils import save_product_image, delete_product_image


@admin_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("admin.dashboard"))
    form = LoginForm()
    if form.validate_on_submit():
        user = AdminUser.query.filter_by(username=form.username.data).first()
        if user and user.check_password(form.password.data):
            login_user(user)
            flash("Welcome back!", "success")
            return redirect(request.args.get("next") or url_for("admin.dashboard"))
        flash("Invalid username or password.", "danger")
    return render_template("login.html", form=form)


@admin_bp.route("/logout")
@login_required
def logout():
    logout_user()
    flash("Logged out.", "info")
    return redirect(url_for("admin.login"))


@admin_bp.route("/")
@login_required
def dashboard():
    stats = {
        "total_products":        Product.query.count(),
        "active_products":       Product.query.filter_by(is_active=True).count(),
        "featured_products":     Product.query.filter_by(featured=True).count(),
        "total_categories":      Category.query.count(),
        "total_inquiries":       Inquiry.query.count(),
        "unread_inquiries":      Inquiry.query.filter_by(is_read=False).count(),
        "total_testimonials":    Testimonial.query.count(),
        "approved_testimonials": Testimonial.query.filter_by(is_approved=True).count(),
    }
    recent_products  = Product.query.order_by(Product.created_at.desc()).limit(5).all()
    recent_inquiries = Inquiry.query.order_by(Inquiry.created_at.desc()).limit(5).all()
    return render_template("dashboard.html", stats=stats,
                           recent_products=recent_products,
                           recent_inquiries=recent_inquiries)


@admin_bp.route("/products")
@login_required
def products():
    page = request.args.get("page", 1, type=int)
    products = Product.query.order_by(Product.created_at.desc()).paginate(page=page, per_page=20, error_out=False)
    return render_template("products_list.html", products=products)


@admin_bp.route("/products/add", methods=["GET", "POST"])
@login_required
def add_product():
    form = ProductForm()
    form.category_id.choices = [(c.id, c.name) for c in Category.query.order_by(Category.name).all()]

    if form.validate_on_submit():
        slug = slugify(form.name.data)
        base, i = slug, 1
        while Product.query.filter_by(slug=slug).first():
            slug = f"{base}-{i}"; i += 1

        product = Product(
            name=form.name.data, slug=slug,
            category_id=form.category_id.data,
            description=form.description.data or "",
            specifications=form.specifications.data or "",
            price=form.price.data, old_price=form.old_price.data,
            stock_quantity=form.stock_quantity.data,
            featured=form.featured.data, is_active=form.is_active.data,
            video_url=form.video_url.data or None,
            video_platform=form.video_platform.data or None,
            image="default_product.jpg",
        )
        db.session.add(product)
        db.session.flush()

        # Save up to 5 images
        files = request.files.getlist("images")
        saved = 0
        for idx, f in enumerate(files[:5]):
            if f and f.filename:
                url = save_product_image(f)
                is_main = (idx == 0)
                db.session.add(ProductImage(
                    product_id=product.id, image_url=url,
                    is_main=is_main, sort_order=idx))
                if is_main:
                    product.image = url
                saved += 1

        db.session.commit()
        flash(f"✅ Product '{product.name}' added with {saved} image(s)!", "success")
        return redirect(url_for("admin.products"))

    return render_template("product_form.html", form=form, action="Add")


@admin_bp.route("/products/<int:pid>/edit", methods=["GET", "POST"])
@login_required
def edit_product(pid):
    product = Product.query.get_or_404(pid)
    form = ProductForm(obj=product)
    form.category_id.choices = [(c.id, c.name) for c in Category.query.order_by(Category.name).all()]

    if form.validate_on_submit():
        product.name           = form.name.data
        product.category_id    = form.category_id.data
        product.description    = form.description.data or ""
        product.specifications = form.specifications.data or ""
        product.price          = form.price.data
        product.old_price      = form.old_price.data
        product.stock_quantity = form.stock_quantity.data
        product.featured       = form.featured.data
        product.is_active      = form.is_active.data
        product.video_url      = form.video_url.data or None
        product.video_platform = form.video_platform.data or None

        # Add new images (up to 5 total)
        files = request.files.getlist("images")
        existing = product.images.count()
        slots = max(0, 5 - existing)
        for idx, f in enumerate(files[:slots]):
            if f and f.filename:
                url = save_product_image(f)
                is_main = (existing == 0 and idx == 0)
                db.session.add(ProductImage(
                    product_id=product.id, image_url=url,
                    is_main=is_main, sort_order=existing + idx))
                if is_main:
                    product.image = url

        db.session.commit()
        flash(f"✅ '{product.name}' updated!", "success")
        return redirect(url_for("admin.products"))

    existing_images = product.images.order_by(ProductImage.sort_order).all()
    return render_template("product_form.html", form=form, product=product,
                           existing_images=existing_images, action="Edit")


@admin_bp.route("/products/<int:pid>/image/<int:iid>/delete", methods=["POST"])
@login_required
def delete_image(pid, iid):
    img = ProductImage.query.get_or_404(iid)
    product = Product.query.get_or_404(pid)
    delete_product_image(img.image_url)
    was_main = img.is_main
    db.session.delete(img)
    db.session.flush()
    if was_main:
        next_img = ProductImage.query.filter_by(product_id=pid).order_by(ProductImage.sort_order).first()
        if next_img:
            next_img.is_main = True
            product.image = next_img.image_url
        else:
            product.image = "default_product.jpg"
    db.session.commit()
    flash("Image deleted.", "info")
    return redirect(url_for("admin.edit_product", pid=pid))


@admin_bp.route("/products/<int:pid>/image/<int:iid>/set-main", methods=["POST"])
@login_required
def set_main_image(pid, iid):
    product = Product.query.get_or_404(pid)
    for img in product.images.all():
        img.is_main = False
    main = ProductImage.query.get_or_404(iid)
    main.is_main  = True
    product.image = main.image_url
    db.session.commit()
    flash("Main image updated!", "success")
    return redirect(url_for("admin.edit_product", pid=pid))


@admin_bp.route("/products/<int:pid>/delete", methods=["POST"])
@login_required
def delete_product(pid):
    product = Product.query.get_or_404(pid)
    for img in product.images.all():
        delete_product_image(img.image_url)
    delete_product_image(product.image)
    db.session.delete(product)
    db.session.commit()
    flash(f"Product deleted.", "warning")
    return redirect(url_for("admin.products"))


@admin_bp.route("/products/<int:pid>/toggle-featured", methods=["POST"])
@login_required
def toggle_featured(pid):
    product = Product.query.get_or_404(pid)
    product.featured = not product.featured
    db.session.commit()
    flash(f"{'Featured' if product.featured else 'Unfeatured'}.", "info")
    return redirect(url_for("admin.products"))


@admin_bp.route("/categories")
@login_required
def categories():
    return render_template("categories.html", categories=Category.query.order_by(Category.name).all())


@admin_bp.route("/categories/add", methods=["GET", "POST"])
@login_required
def add_category():
    form = CategoryForm()
    if form.validate_on_submit():
        slug = slugify(form.name.data)
        if Category.query.filter_by(slug=slug).first():
            flash("Category already exists.", "danger")
        else:
            db.session.add(Category(name=form.name.data, slug=slug,
                                    icon=form.icon.data or "🛒",
                                    description=form.description.data or ""))
            db.session.commit()
            flash("Category added!", "success")
            return redirect(url_for("admin.categories"))
    return render_template("category_form.html", form=form, action="Add")


@admin_bp.route("/categories/<int:cid>/edit", methods=["GET", "POST"])
@login_required
def edit_category(cid):
    cat = Category.query.get_or_404(cid)
    form = CategoryForm(obj=cat)
    if form.validate_on_submit():
        cat.name = form.name.data; cat.slug = slugify(form.name.data)
        cat.icon = form.icon.data or "🛒"; cat.description = form.description.data or ""
        db.session.commit()
        flash("Category updated!", "success")
        return redirect(url_for("admin.categories"))
    return render_template("category_form.html", form=form, cat=cat, action="Edit")


@admin_bp.route("/categories/<int:cid>/delete", methods=["POST"])
@login_required
def delete_category(cid):
    cat = Category.query.get_or_404(cid)
    if cat.product_count > 0:
        flash("Cannot delete category with products.", "danger")
    else:
        db.session.delete(cat); db.session.commit()
        flash("Category deleted.", "warning")
    return redirect(url_for("admin.categories"))


@admin_bp.route("/inquiries")
@login_required
def inquiries():
    page = request.args.get("page", 1, type=int)
    inquiries = Inquiry.query.order_by(Inquiry.created_at.desc()).paginate(page=page, per_page=20, error_out=False)
    return render_template("inquiries.html", inquiries=inquiries)


@admin_bp.route("/inquiries/<int:iid>")
@login_required
def inquiry_detail(iid):
    inquiry = Inquiry.query.get_or_404(iid)
    inquiry.is_read = True; db.session.commit()
    return render_template("inquiry_detail.html", inquiry=inquiry)


@admin_bp.route("/inquiries/<int:iid>/delete", methods=["POST"])
@login_required
def delete_inquiry(iid):
    inquiry = Inquiry.query.get_or_404(iid)
    db.session.delete(inquiry); db.session.commit()
    flash("Inquiry deleted.", "warning")
    return redirect(url_for("admin.inquiries"))


@admin_bp.route("/testimonials")
@login_required
def testimonials():
    return render_template("testimonials.html",
                           testimonials=Testimonial.query.order_by(Testimonial.created_at.desc()).all())


@admin_bp.route("/testimonials/add", methods=["GET", "POST"])
@login_required
def add_testimonial():
    form = TestimonialForm()
    if form.validate_on_submit():
        db.session.add(Testimonial(customer_name=form.customer_name.data,
                                   location=form.location.data or "Ilorin, Kwara State",
                                   message=form.message.data, rating=form.rating.data,
                                   is_approved=form.is_approved.data))
        db.session.commit()
        flash("Testimonial added!", "success")
        return redirect(url_for("admin.testimonials"))
    return render_template("testimonial_form.html", form=form, action="Add")


@admin_bp.route("/testimonials/<int:tid>/edit", methods=["GET", "POST"])
@login_required
def edit_testimonial(tid):
    t = Testimonial.query.get_or_404(tid)
    form = TestimonialForm(obj=t)
    if form.validate_on_submit():
        t.customer_name = form.customer_name.data
        t.location = form.location.data or "Ilorin, Kwara State"
        t.message = form.message.data; t.rating = form.rating.data
        t.is_approved = form.is_approved.data
        db.session.commit()
        flash("Testimonial updated!", "success")
        return redirect(url_for("admin.testimonials"))
    return render_template("testimonial_form.html", form=form, t=t, action="Edit")


@admin_bp.route("/testimonials/<int:tid>/delete", methods=["POST"])
@login_required
def delete_testimonial(tid):
    t = Testimonial.query.get_or_404(tid)
    db.session.delete(t); db.session.commit()
    flash("Testimonial deleted.", "warning")
    return redirect(url_for("admin.testimonials"))


@admin_bp.route("/testimonials/<int:tid>/toggle", methods=["POST"])
@login_required
def toggle_testimonial(tid):
    t = Testimonial.query.get_or_404(tid)
    t.is_approved = not t.is_approved; db.session.commit()
    flash(f"{'Approved' if t.is_approved else 'Hidden'}.", "info")
    return redirect(url_for("admin.testimonials"))

@admin_bp.route("/reviews")
@login_required
def reviews():
    status = request.args.get("status", "pending")
    if status not in ("pending", "approved", "all"):
        status = "pending"
    query = ProductReview.query
    if status != "all":
        query = query.filter_by(is_approved=(status == "approved"))
    product_id = request.args.get("product_id", type=int)
    if product_id:
        query = query.filter_by(product_id=product_id)
    page = max(1, request.args.get("page", 1, type=int))
    items = query.order_by(ProductReview.created_at.desc(), ProductReview.id.desc()).paginate(page=page, per_page=25, error_out=False)
    return render_template("reviews.html", reviews=items, status=status, product_id=product_id,
                           products=Product.query.order_by(Product.name).all(),
                           pending_count=ProductReview.query.filter_by(is_approved=False).count())


@admin_bp.route("/reviews/<int:rid>/moderate", methods=["POST"])
@login_required
def moderate_review(rid):
    review = ProductReview.query.get_or_404(rid)
    action = request.form.get("action")
    if action == "delete":
        db.session.delete(review)
    elif action == "approve":
        review.is_approved = True
    elif action == "hide":
        review.is_approved = False
    elif action == "reply":
        reply = request.form.get("reply", "").strip()
        if len(reply) > 1000:
            flash("Reply must be at most 1000 characters.", "warning")
            return redirect(url_for("admin.reviews", status="all"))
        review.admin_reply = reply
    else:
        flash("Unknown review action.", "warning")
        return redirect(url_for("admin.reviews", status="all"))
    db.session.commit()
    flash("Review updated.", "success")
    return redirect(url_for("admin.reviews", status="all"))
