"""
Seed data for Dinely menu.
Converted 1:1 from the original frontend script.js menuItems array.
"""

MENU_ITEMS = [
    # Breakfast
    {"id": 1, "name": "Masala Dosa", "price": 70, "description": "A classic South Indian delight with a spiced potato filling.", "category": "Breakfast", "tags": ["Veg"], "image_url": "Masala Dosa.jpg", "calories": 250, "protein_g": 6, "carbs_g": 40, "fat_g": 8, "sugar_g": 3, "sodium_mg": 480},
    {"id": 2, "name": "Poha", "price": 45, "description": "Light and healthy flattened rice with mustard seeds and peanuts.", "category": "Breakfast", "tags": ["Veg"], "image_url": "Poha.jpg", "calories": 180, "protein_g": 4, "carbs_g": 32, "fat_g": 5, "sugar_g": 4, "sodium_mg": 350},
    {"id": 3, "name": "Idli Sambhar", "price": 60, "description": "Steamed rice cakes served with a flavorful lentil stew.", "category": "Breakfast", "tags": ["Veg"], "image_url": "Idli Sambhar.jpg", "calories": 220, "protein_g": 8, "carbs_g": 38, "fat_g": 4, "sugar_g": 5, "sodium_mg": 520},
    {"id": 4, "name": "Aloo Paratha", "price": 80, "description": "Whole wheat flatbread stuffed with spiced mashed potatoes.", "category": "Breakfast", "tags": ["Veg"], "image_url": "Aloo Paratha.jpg", "calories": 320, "protein_g": 7, "carbs_g": 45, "fat_g": 13, "sugar_g": 3, "sodium_mg": 430},
    {"id": 5, "name": "Paneer Sandwich", "price": 95, "description": "Grilled sandwich with crumbled paneer and fresh veggies.", "category": "Breakfast", "tags": ["Veg"], "image_url": "Paneer Sandwich.jpeg", "calories": 290, "protein_g": 11, "carbs_g": 32, "fat_g": 13, "sugar_g": 5, "sodium_mg": 460},
    {"id": 6, "name": "Upma", "price": 50, "description": "Savory roasted semolina porridge with vegetables.", "category": "Breakfast", "tags": ["Veg"], "image_url": "Upma.jpg", "calories": 210, "protein_g": 5, "carbs_g": 34, "fat_g": 7, "sugar_g": 3, "sodium_mg": 380},
    {"id": 7, "name": "Mixed Sprouts Salad", "price": 85, "description": "A refreshing salad with mixed sprouts, cucumber, and tomatoes.", "category": "Breakfast", "tags": ["Veg"], "image_url": "Mixed Sprouts Salad.jpg", "calories": 140, "protein_g": 9, "carbs_g": 20, "fat_g": 3, "sugar_g": 6, "sodium_mg": 210},
    {"id": 8, "name": "Corn Chaat", "price": 65, "description": "Sweet corn mixed with onions, tomatoes, and tangy spices.", "category": "Breakfast", "tags": ["Veg"], "image_url": "Corn Chat.jpeg", "calories": 160, "protein_g": 4, "carbs_g": 28, "fat_g": 4, "sugar_g": 8, "sodium_mg": 320},
    {"id": 9, "name": "French Toast", "price": 75, "description": "Classic toast dipped in a sweet batter and pan-fried to perfection.", "category": "Breakfast", "tags": ["Veg"], "image_url": "French Toast.jpg", "calories": 260, "protein_g": 8, "carbs_g": 30, "fat_g": 11, "sugar_g": 12, "sodium_mg": 340},
    {"id": 10, "name": "Methi Thepla", "price": 60, "description": "Gujarati spiced flatbread with fenugreek leaves.", "category": "Breakfast", "tags": ["Veg"], "image_url": "Methi Thepla.jpg", "calories": 230, "protein_g": 6, "carbs_g": 32, "fat_g": 9, "sugar_g": 2, "sodium_mg": 400},

    # Lunch
    {"id": 11, "name": "Paneer Butter Masala", "price": 220, "description": "Creamy tomato-based curry with soft paneer cubes.", "category": "Lunch", "tags": ["Veg"], "image_url": "Paneer Butter Masala.jpeg", "calories": 420, "protein_g": 15, "carbs_g": 18, "fat_g": 32, "sugar_g": 9, "sodium_mg": 680},
    {"id": 12, "name": "Dal Tadka", "price": 120, "description": "Yellow lentils tempered with ghee, cumin, and garlic.", "category": "Lunch", "tags": ["Veg"], "image_url": "Dal Tadka.jpg", "calories": 220, "protein_g": 11, "carbs_g": 28, "fat_g": 7, "sugar_g": 3, "sodium_mg": 520},
    {"id": 13, "name": "Mushroom Masala", "price": 200, "description": "Spicy mushroom curry in a rich, onion-tomato gravy.", "category": "Lunch", "tags": ["Veg"], "image_url": "Mushroom Masala.jpg", "calories": 240, "protein_g": 7, "carbs_g": 16, "fat_g": 16, "sugar_g": 6, "sodium_mg": 560},
    {"id": 14, "name": "Veg Biryani", "price": 180, "description": "Fragrant basmati rice cooked with mixed vegetables and spices.", "category": "Lunch", "tags": ["Veg"], "image_url": "Biryani.jpg", "calories": 380, "protein_g": 8, "carbs_g": 62, "fat_g": 11, "sugar_g": 5, "sodium_mg": 610},
    {"id": 15, "name": "Paneer Lababdar", "price": 240, "description": "Paneer in a spicy, tangy, and slightly sweet gravy.", "category": "Lunch", "tags": ["Veg"], "image_url": "Paneer Lababdar.jpeg", "calories": 440, "protein_g": 16, "carbs_g": 20, "fat_g": 33, "sugar_g": 10, "sodium_mg": 700},
    {"id": 16, "name": "Jeera Rice", "price": 80, "description": "Aromatic basmati rice tossed with roasted cumin seeds.", "category": "Lunch", "tags": ["Veg"], "image_url": "Jeera Rice.jpg", "calories": 260, "protein_g": 5, "carbs_g": 50, "fat_g": 5, "sugar_g": 1, "sodium_mg": 220},
    {"id": 17, "name": "Mix Veg Curry", "price": 160, "description": "Assorted vegetables cooked in a flavorful curry sauce.", "category": "Lunch", "tags": ["Veg"], "image_url": "Mixed Veg Curry.jpg", "calories": 210, "protein_g": 6, "carbs_g": 20, "fat_g": 12, "sugar_g": 7, "sodium_mg": 480},
    {"id": 18, "name": "Soya Keema", "price": 180, "description": "Spicy minced soya granules cooked in a rich, thick gravy.", "category": "Lunch", "tags": ["Veg"], "image_url": "Soya Keema.jpg", "calories": 300, "protein_g": 22, "carbs_g": 18, "fat_g": 15, "sugar_g": 5, "sodium_mg": 600},
    {"id": 19, "name": "Tandoori Roti", "price": 25, "description": "A classic Indian flatbread cooked in a clay oven.", "category": "Lunch", "tags": ["Veg"], "image_url": "Tandoori Roti.jpeg", "calories": 100, "protein_g": 3, "carbs_g": 18, "fat_g": 2, "sugar_g": 1, "sodium_mg": 150},
    {"id": 20, "name": "Chole Bhature", "price": 150, "description": "Spicy chickpea curry served with puffed fried bread.", "category": "Lunch", "tags": ["Veg"], "image_url": "Chole Bhature.jpg", "calories": 480, "protein_g": 13, "carbs_g": 58, "fat_g": 21, "sugar_g": 8, "sodium_mg": 720},

    # Fastfood
    {"id": 21, "name": "Veg Burger", "price": 110, "description": "A wholesome burger with a crispy veg patty and fresh toppings.", "category": "Fastfood", "tags": ["Veg"], "image_url": "Veg Burger.jpg", "calories": 380, "protein_g": 9, "carbs_g": 46, "fat_g": 16, "sugar_g": 7, "sodium_mg": 650},
    {"id": 22, "name": "Veg Shawarma", "price": 140, "description": "Spiced veg mix wrapped in pita bread with tahini sauce.", "category": "Fastfood", "tags": ["Veg"], "image_url": "Veg Shawarma.jpg", "calories": 340, "protein_g": 10, "carbs_g": 38, "fat_g": 15, "sugar_g": 5, "sodium_mg": 590},
    {"id": 23, "name": "French Fries", "price": 70, "description": "Crispy, golden-brown potato fries with a sprinkle of salt.", "category": "Fastfood", "tags": ["Veg"], "image_url": "French Fries.jpg", "calories": 320, "protein_g": 4, "carbs_g": 40, "fat_g": 16, "sugar_g": 1, "sodium_mg": 380},
    {"id": 24, "name": "Paneer Wrap", "price": 130, "description": "Grilled paneer and veggies wrapped in a soft tortilla.", "category": "Fastfood", "tags": ["Veg"], "image_url": "Paneer Wrap.jpg", "calories": 360, "protein_g": 13, "carbs_g": 34, "fat_g": 18, "sugar_g": 4, "sodium_mg": 540},
    {"id": 25, "name": "Falafel Wrap", "price": 120, "description": "Crispy chickpea falafel with fresh vegetables and hummus.", "category": "Fastfood", "tags": ["Veg"], "image_url": "Falafal Wrap.jpg", "calories": 330, "protein_g": 11, "carbs_g": 40, "fat_g": 14, "sugar_g": 4, "sodium_mg": 500},
    {"id": 26, "name": "Veg Pizza Slice", "price": 160, "description": "A slice of delicious pizza topped with assorted vegetables and cheese.", "category": "Fastfood", "tags": ["Veg"], "image_url": "Veg Pizza Slice.jpeg", "calories": 270, "protein_g": 9, "carbs_g": 30, "fat_g": 12, "sugar_g": 5, "sodium_mg": 560},
    {"id": 27, "name": "Veg Nuggets", "price": 130, "description": "Crispy and savoury vegetable nuggets, perfect for a snack.", "category": "Fastfood", "tags": ["Veg"], "image_url": "Veg Nugetts.jpg", "calories": 300, "protein_g": 8, "carbs_g": 28, "fat_g": 17, "sugar_g": 3, "sodium_mg": 480},
    {"id": 28, "name": "Masala Fries", "price": 90, "description": "French fries seasoned with a special blend of Indian spices.", "category": "Fastfood", "tags": ["Veg"], "image_url": "Masala Fries.jpeg", "calories": 340, "protein_g": 4, "carbs_g": 42, "fat_g": 17, "sugar_g": 2, "sodium_mg": 520},
    {"id": 29, "name": "Cheese Sticks", "price": 120, "description": "Golden fried bread sticks with a cheesy stuffing.", "category": "Fastfood", "tags": ["Veg"], "image_url": "Cheese Sticks.jpeg", "calories": 310, "protein_g": 10, "carbs_g": 26, "fat_g": 19, "sugar_g": 3, "sodium_mg": 560},
    {"id": 30, "name": "Samosa Burger", "price": 125, "description": "A unique fusion burger with a samosa patty and tamarind chutney.", "category": "Fastfood", "tags": ["Veg"], "image_url": "Samosa Burger.jpeg", "calories": 400, "protein_g": 9, "carbs_g": 48, "fat_g": 19, "sugar_g": 6, "sodium_mg": 640},

    # Dinner
    {"id": 31, "name": "Veg Biryani (Special)", "price": 330, "description": "Aromatic basmati rice cooked with exotic vegetables and secret spices.", "category": "Dinner", "tags": ["Veg"], "image_url": "Veg Biryani.jpg", "calories": 420, "protein_g": 9, "carbs_g": 66, "fat_g": 13, "sugar_g": 6, "sodium_mg": 640},
    {"id": 32, "name": "Palak Paneer", "price": 200, "description": "Cubes of soft paneer in a creamy, pureed spinach gravy.", "category": "Dinner", "tags": ["Veg"], "image_url": "Palak Paneer.jpeg", "calories": 350, "protein_g": 14, "carbs_g": 14, "fat_g": 26, "sugar_g": 5, "sodium_mg": 590},
    {"id": 33, "name": "Dal Makhani", "price": 160, "description": "Black lentils and kidney beans slow-cooked in a rich, buttery sauce.", "category": "Dinner", "tags": ["Veg"], "image_url": "Dal Makhani.jpeg", "calories": 320, "protein_g": 12, "carbs_g": 26, "fat_g": 18, "sugar_g": 4, "sodium_mg": 610},
    {"id": 34, "name": "Mushroom Do Pyaza", "price": 210, "description": "A semi-dry curry with mushrooms and a generous amount of onions.", "category": "Dinner", "tags": ["Veg"], "image_url": "Mushroom Do Pyaza.jpeg", "calories": 230, "protein_g": 6, "carbs_g": 18, "fat_g": 15, "sugar_g": 7, "sodium_mg": 540},
    {"id": 35, "name": "Soya Chaap", "price": 280, "description": "Tender soya chaap pieces cooked in a rich and creamy gravy.", "category": "Dinner", "tags": ["Veg"], "image_url": "Soya Chap.jpeg", "calories": 380, "protein_g": 24, "carbs_g": 20, "fat_g": 22, "sugar_g": 5, "sodium_mg": 630},
    {"id": 36, "name": "Malai Kofta", "price": 210, "description": "Soft paneer and potato dumplings served in a creamy, luscious gravy.", "category": "Dinner", "tags": ["Veg"], "image_url": "Malai kofta.jpeg", "calories": 430, "protein_g": 11, "carbs_g": 30, "fat_g": 30, "sugar_g": 11, "sodium_mg": 660},
    {"id": 37, "name": "Naan Basket", "price": 60, "description": "An assortment of fresh, fluffy naans.", "category": "Dinner", "tags": ["Veg"], "image_url": "Naan Basket.jpg", "calories": 280, "protein_g": 7, "carbs_g": 46, "fat_g": 8, "sugar_g": 3, "sodium_mg": 380},
    {"id": 38, "name": "Corn & Peas Kurma", "price": 240, "description": "Sweet corn and green peas in a smooth, coconut-based curry.", "category": "Dinner", "tags": ["Veg"], "image_url": "Corn & Peas Kurma.jpg", "calories": 260, "protein_g": 6, "carbs_g": 24, "fat_g": 15, "sugar_g": 8, "sodium_mg": 480},
    {"id": 39, "name": "Veg Fried Rice", "price": 140, "description": "Wok-tossed rice with assorted vegetables and soy sauce.", "category": "Dinner", "tags": ["Veg"], "image_url": "Veg Fried Rice.jpg", "calories": 340, "protein_g": 7, "carbs_g": 54, "fat_g": 10, "sugar_g": 4, "sodium_mg": 620},
    {"id": 40, "name": "Paneer Tikka", "price": 230, "description": "Marinated paneer chunks grilled to perfection.", "category": "Dinner", "tags": ["Veg"], "image_url": "Paneer Tikka.jpg", "calories": 300, "protein_g": 18, "carbs_g": 8, "fat_g": 21, "sugar_g": 4, "sodium_mg": 520},
]


# ---------------------------------------------------------------------------
# Restaurant floor plan seed data (Table Reservation System)
# ---------------------------------------------------------------------------
# pos_x / pos_y are percentages (0-100) placing each table inside the
# floor-plan canvas on the reservation page, so the layout stays responsive.
RESTAURANT_TABLES = [
    # -- Window row --
    {"id": 1, "label": "T1", "section": "Window", "capacity": 2, "shape": "round", "pos_x": 10, "pos_y": 14},
    {"id": 2, "label": "T2", "section": "Window", "capacity": 2, "shape": "round", "pos_x": 27, "pos_y": 14},
    {"id": 3, "label": "T3", "section": "Window", "capacity": 4, "shape": "square", "pos_x": 46, "pos_y": 14},

    # -- Main Hall --
    {"id": 4, "label": "T4", "section": "Main Hall", "capacity": 4, "shape": "square", "pos_x": 14, "pos_y": 45},
    {"id": 5, "label": "T5", "section": "Main Hall", "capacity": 4, "shape": "square", "pos_x": 34, "pos_y": 45},
    {"id": 6, "label": "T6", "section": "Main Hall", "capacity": 6, "shape": "square", "pos_x": 55, "pos_y": 40},
    {"id": 7, "label": "T7", "section": "Main Hall", "capacity": 6, "shape": "square", "pos_x": 76, "pos_y": 40},
    {"id": 8, "label": "T8", "section": "Main Hall", "capacity": 2, "shape": "round", "pos_x": 14, "pos_y": 68},
    {"id": 9, "label": "T9", "section": "Main Hall", "capacity": 2, "shape": "round", "pos_x": 34, "pos_y": 68},

    # -- Patio --
    {"id": 10, "label": "T10", "section": "Patio", "capacity": 4, "shape": "round", "pos_x": 58, "pos_y": 78},
    {"id": 11, "label": "T11", "section": "Patio", "capacity": 4, "shape": "round", "pos_x": 78, "pos_y": 78},
    {"id": 12, "label": "T12", "section": "Patio", "capacity": 6, "shape": "square", "pos_x": 90, "pos_y": 62},
]
