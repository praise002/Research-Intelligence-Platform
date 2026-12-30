from src.exceptions import ARCIPError


class ProductAlreadyExists(ARCIPError):
    message = "You already have a product with this name"
    error_code = "product_already_exists"


class ProductLimitReached(ARCIPError):
    message = "Your plan does not allow more products"
    error_code = "product_limit_reached"


class ProductHasCompetitors(ARCIPError):
    message = "Delete this product's competitors first"
    error_code = "product_has_competitors"


class UnsafeProductWebsite(ARCIPError):
    message = "Please provide the address of a public website"
    error_code = "unsafe_url"
