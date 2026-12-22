"""
List all the application graphs to be used for evaluation.
"""

hotel_reservation = {
    "services": [
        "frontend",
        "search",
        "reservation",
        "user",
        "recommendation",
        "profile",
        "geo",
        "rate",
        "memcached-profile",
        "memcached-rate",
        "memcached-reserve",
        "mongodb-geo",
        "mongodb-profile",
        "mongodb-rate",
        "mongodb-recommendation",
        "mongodb-reservation",
        "mongodb-user",
    ],
    "request_types": {
        "by_service": [
            ["frontend", "user"],
            ["frontend", "recommendation", "profile"],
            ["frontend", "search", "geo", "rate", "reservation", "profile"],
            ["frontend", "reservation", "user"],
        ],
        "by_all_services": [
            ["frontend", "user", "mongodb-user"],
            [
                "frontend",
                "recommendation",
                "profile",
                "mongodb-recommendation",
                "mongodb-profile",
                "memcached-profile",
            ],
            [
                "frontend",
                "search",
                "geo",
                "rate",
                "reservation",
                "mongodb-geo",
                "memcached-rate",
                "mongodb-rate",
                "mongodb-reservation",
            ],
            [
                "frontend",
                "reservation",
                "user",
                "mongodb-reservation",
                "mongodb-user",
            ],
        ],
        "by_type": ["user", "recommend", "search", "reserve"],
    },
    "frontend_service": "frontend",
}

social_network = {
    "services": [
        "compose-post-service",
        "home-timeline-redis",
        "home-timeline-service",
        "media-frontend",
        "media-memcached",
        "media-mongodb",
        "media-service",
        "nginx-thrift",
        "post-storage-memcached",
        "post-storage-mongodb",
        "post-storage-service",
        "social-graph-mongodb",
        "social-graph-redis",
        "social-graph-service",
        "text-service",
        "unique-id-service",
        "url-shorten-memcached",
        "url-shorten-mongodb",
        "url-shorten-service",
        "user-memcached",
        "user-mention-service",
        "user-mongodb",
        "user-service",
        "user-timeline-mongodb",
        "user-timeline-redis",
        "user-timeline-service",
    ],
    "request_types": {
        "by_service": [
            [
                "nginx-web-server",
                "compose-post-service",
                "text-service",
                "media-service",
                "unique-id-service",
                "user-mention-service",
                "user-service",
                "user-timeline-service",
                "home-timeline-service",
                "post-storage-service",
                "social-graph-service",
                "url-shorten-service",
            ],
            ["nginx-web-server", "home-timeline-service", "post-storage-service"],
            ["nginx-web-server", "user-timeline-service", "post-storage-service"],
        ],
        "by_all_services": [
            [
                "nginx-thrift",
                "compose-post-service",
                "text-service",
                "media-service",
                "unique-id-service",
                "user-mention-service",
                "user-service",
                "user-timeline-service",
                "home-timeline-service",
                "post-storage-service",
                "social-graph-service",
                "url-shorten-service",
                "media-memcached",
                "media-mongodb",
                "user-memcached",
                "user-mongodb",
                "user-timeline-mongodb",
                "user-timeline-redis",
                "home-timeline-redis",
                "post-storage-memcached",
                "post-storage-mongodb",
                "social-graph-mongodb",
                "social-graph-redis",
                "url-shorten-memcached",
                "url-shorten-mongodb",
            ],
            [
                "nginx-thrift",
                "home-timeline-service",
                "post-storage-service",
                "home-timeline-redis",
                "post-storage-memcached",
                "post-storage-mongodb",
            ],
            [
                "nginx-thrift",
                "user-timeline-service",
                "post-storage-service",
                "user-timeline-mongodb",
                "user-timeline-redis",
                "post-storage-memcached",
                "post-storage-mongodb",
            ],
        ],
        "by_type": ["compose_post", "read_home_timeline", "read_user_timeline"],
    },
    "frontend_service": "nginx-thrift",
}

# Online Boutique v0.10.3 (app name "boutique"). Request types are the tasks in
# client/locust_boutique.py. Call paths come from the frontend handlers and
# include the page that each POST redirects to (setCurrency -> /,
# addToCart -> /cart), since the client measures the whole redirect chain.
online_boutique = {
    "services": [
        "frontend",
        "adservice",
        "cartservice",
        "checkoutservice",
        "currencyservice",
        "emailservice",
        "paymentservice",
        "productcatalogservice",
        "recommendationservice",
        "shippingservice",
        "redis-cart",
    ],
    "request_types": {
        # Jaeger-only (unused unless controller.py runs with --use_samples);
        # tracing is disabled in the stock v0.10.3 manifests.
        "by_service": [
            ["frontend", "adservice", "cartservice", "currencyservice", "productcatalogservice"],
            ["frontend", "adservice", "cartservice", "currencyservice", "productcatalogservice"],
            [
                "frontend",
                "adservice",
                "cartservice",
                "currencyservice",
                "productcatalogservice",
                "recommendationservice",
            ],
            [
                "frontend",
                "cartservice",
                "currencyservice",
                "productcatalogservice",
                "recommendationservice",
                "shippingservice",
            ],
            [
                "frontend",
                "cartservice",
                "currencyservice",
                "productcatalogservice",
                "recommendationservice",
                "shippingservice",
            ],
            [
                "frontend",
                "cartservice",
                "checkoutservice",
                "currencyservice",
                "emailservice",
                "paymentservice",
                "productcatalogservice",
                "recommendationservice",
                "shippingservice",
            ],
        ],
        "by_all_services": [
            # index: currencies, products, cart, ads
            [
                "frontend",
                "adservice",
                "cartservice",
                "currencyservice",
                "productcatalogservice",
                "redis-cart",
            ],
            # setCurrency: sets a cookie, then redirects to index
            [
                "frontend",
                "adservice",
                "cartservice",
                "currencyservice",
                "productcatalogservice",
                "redis-cart",
            ],
            # browseProduct: product page, recommendations (-> catalog), ads
            [
                "frontend",
                "adservice",
                "cartservice",
                "currencyservice",
                "productcatalogservice",
                "recommendationservice",
                "redis-cart",
            ],
            # addToCart: insert into cart, then redirects to viewCart
            [
                "frontend",
                "cartservice",
                "currencyservice",
                "productcatalogservice",
                "recommendationservice",
                "redis-cart",
                "shippingservice",
            ],
            # viewCart: cart, shipping quote, recommendations, prices
            [
                "frontend",
                "cartservice",
                "currencyservice",
                "productcatalogservice",
                "recommendationservice",
                "redis-cart",
                "shippingservice",
            ],
            # checkout: checkoutservice.PlaceOrder fans out to cart, catalog,
            # currency, shipping, payment, email; frontend adds recommendations
            [
                "frontend",
                "cartservice",
                "checkoutservice",
                "currencyservice",
                "emailservice",
                "paymentservice",
                "productcatalogservice",
                "recommendationservice",
                "redis-cart",
                "shippingservice",
            ],
        ],
        "by_type": ["index", "setCurrency", "browseProduct", "addToCart", "viewCart", "checkout"],
    },
    "frontend_service": "frontend",
}

# TeaStore (app name "teastore"). Request types are the tasks in
# client/locust_teastore.py. Every webui page checks the session with auth and
# loads categories from persistence (-> db) and images from image; the registry
# only does service discovery and is on no request path. Recommender and image
# call persistence only at startup, not per request. checkout_confirm posts no
# order details, so TeaStore re-renders the order page instead of placing an
# order (CartActionServlet.confirmOrder).
teastore = {
    "services": [
        "teastore-webui",
        "teastore-auth",
        "teastore-persistence",
        "teastore-image",
        "teastore-recommender",
        "teastore-registry",
        "teastore-db",
    ],
    "request_types": {
        # Jaeger-only (unused unless controller.py runs with --use_samples).
        "by_service": [
            ["teastore-webui", "teastore-auth", "teastore-persistence", "teastore-image"],
            ["teastore-webui", "teastore-auth", "teastore-persistence", "teastore-image"],
            ["teastore-webui", "teastore-auth", "teastore-persistence", "teastore-image"],
            [
                "teastore-webui",
                "teastore-auth",
                "teastore-persistence",
                "teastore-image",
                "teastore-recommender",
            ],
            [
                "teastore-webui",
                "teastore-auth",
                "teastore-persistence",
                "teastore-image",
                "teastore-recommender",
            ],
            [
                "teastore-webui",
                "teastore-auth",
                "teastore-persistence",
                "teastore-image",
                "teastore-recommender",
            ],
            ["teastore-webui", "teastore-auth", "teastore-persistence", "teastore-image"],
            ["teastore-webui", "teastore-auth", "teastore-persistence", "teastore-image"],
        ],
        "by_all_services": [
            # index
            ["teastore-webui", "teastore-auth", "teastore-persistence", "teastore-image", "teastore-db"],
            # login: auth checks the user in persistence, then redirects to index
            ["teastore-webui", "teastore-auth", "teastore-persistence", "teastore-image", "teastore-db"],
            # browseCategory
            ["teastore-webui", "teastore-auth", "teastore-persistence", "teastore-image", "teastore-db"],
            # viewProduct: adds recommendations
            [
                "teastore-webui",
                "teastore-auth",
                "teastore-persistence",
                "teastore-image",
                "teastore-recommender",
                "teastore-db",
            ],
            # addToCart: auth adds the item (-> persistence), then redirects to viewCart
            [
                "teastore-webui",
                "teastore-auth",
                "teastore-persistence",
                "teastore-image",
                "teastore-recommender",
                "teastore-db",
            ],
            # viewCart
            [
                "teastore-webui",
                "teastore-auth",
                "teastore-persistence",
                "teastore-image",
                "teastore-recommender",
                "teastore-db",
            ],
            # checkout: redirects to the order page
            ["teastore-webui", "teastore-auth", "teastore-persistence", "teastore-image", "teastore-db"],
            # checkout_confirm: no order details posted -> order page again
            ["teastore-webui", "teastore-auth", "teastore-persistence", "teastore-image", "teastore-db"],
        ],
        "by_type": [
            "index",
            "login",
            "browseCategory",
            "viewProduct",
            "addToCart",
            "viewCart",
            "checkout",
            "checkout_confirm",
        ],
    },
    "frontend_service": "teastore-webui",
}
