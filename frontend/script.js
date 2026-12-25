// ---------------------------------------------------------------------------
// Dinely - frontend logic
// Menu data and orders now come from the Flask + SQLite backend instead of
// a hard-coded array / localStorage. The cart itself stays in localStorage
// so it survives page navigation and refreshes, exactly like before.
// ---------------------------------------------------------------------------

const API_BASE = ""; // same origin as the page (Flask serves both frontend + API)

// ---------------------------------------------------------------------------
// LIVE ORDER TRACKING - shared by bill.html (post-checkout) and track.html
// (public "Track My Order" lookup). Kept here, top-level, so both pages
// call the exact same rendering/subscription logic instead of duplicating it.
// ---------------------------------------------------------------------------
const TRACKER_STATUS_STEPS = ['Pending', 'Preparing', 'Ready', 'Completed'];
const TRACKER_STATUS_LABELS = {
    'Dine-in': { Pending: 'Order Received', Preparing: 'Preparing', Ready: 'Ready to Serve', Completed: 'Served' },
    'Takeaway': { Pending: 'Order Received', Preparing: 'Preparing', Ready: 'Ready for Pickup', Completed: 'Picked Up' },
    'Delivery': { Pending: 'Order Received', Preparing: 'Preparing', Ready: 'Out for Delivery', Completed: 'Delivered' },
};
const TRACKER_STATUS_ICONS = { Pending: 'fa-receipt', Preparing: 'fa-kitchen-set', Ready: 'fa-box-open', Completed: 'fa-circle-check' };

function renderTracker(order, container) {
    if (!container) return;

    if (order.status === 'Cancelled') {
        container.innerHTML = `
            <div class="tracker-cancelled">
                <i class="fas fa-circle-xmark"></i>
                <span>This order has been cancelled. Please contact us if you have questions.</span>
            </div>
        `;
        return;
    }

    const labels = TRACKER_STATUS_LABELS[order.orderType] || TRACKER_STATUS_LABELS['Takeaway'];
    const currentIndex = Math.max(0, TRACKER_STATUS_STEPS.indexOf(order.status));

    container.innerHTML = `
        <div class="tracker-live-badge"><span class="tracker-live-dot"></span> Live</div>
        <div class="tracker-steps">
            ${TRACKER_STATUS_STEPS.map((step, i) => `
                <div class="tracker-step ${i <= currentIndex ? 'done' : ''} ${i === currentIndex ? 'current' : ''}">
                    <div class="tracker-step-dot"><i class="fas ${TRACKER_STATUS_ICONS[step]}"></i></div>
                    <span class="tracker-step-label">${labels[step]}</span>
                </div>
                ${i < TRACKER_STATUS_STEPS.length - 1 ? `<div class="tracker-line ${i < currentIndex ? 'done' : ''}"></div>` : ''}
            `).join('')}
        </div>
        ${order.status !== 'Completed' ? `<p class="tracker-eta"><i class="fas fa-clock"></i> Estimated time: ~${order.estimatedMinutes} minutes</p>` : `<p class="tracker-eta tracker-eta-done"><i class="fas fa-circle-check"></i> Order complete. Enjoy!</p>`}
    `;
}

// Leaflet map instances, keyed by container id, so repeated updates move
// the existing markers instead of tearing down/rebuilding the map.
const _trackerMaps = {};

function renderDeliveryMap(order, container) {
    if (!container) return;

    if (order.orderType !== 'Delivery' || !order.delivery) {
        container.style.display = 'none';
        return;
    }
    container.style.display = 'block';

    if (typeof L === 'undefined') {
        container.innerHTML = '<p class="tracker-map-unavailable"><i class="fas fa-map"></i> Map unavailable right now.</p>';
        return;
    }

    const { restaurant, dropoff, rider } = order.delivery;
    let entry = _trackerMaps[container.id];

    if (!entry) {
        container.innerHTML = '';
        const map = L.map(container, { zoomControl: false, attributionControl: false })
            .setView([restaurant.lat, restaurant.lng], 13);
        L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 18 }).addTo(map);

        const pin = (cls, icon) => L.divIcon({ className: `map-pin ${cls}`, html: `<i class="fas ${icon}"></i>`, iconSize: [32, 32], iconAnchor: [16, 16] });

        L.marker([restaurant.lat, restaurant.lng], { icon: pin('map-pin-restaurant', 'fa-store') })
            .addTo(map).bindTooltip('Dinely');
        L.marker([dropoff.lat, dropoff.lng], { icon: pin('map-pin-dropoff', 'fa-house') })
            .addTo(map).bindTooltip('Delivery address');

        entry = { map, riderMarker: null, riderIcon: pin('map-pin-rider', 'fa-motorcycle') };
        _trackerMaps[container.id] = entry;
        map.fitBounds([[restaurant.lat, restaurant.lng], [dropoff.lat, dropoff.lng]], { padding: [40, 40] });
        setTimeout(() => map.invalidateSize(), 150); // container may have been display:none at creation time
    }

    if (rider) {
        if (!entry.riderMarker) {
            entry.riderMarker = L.marker([rider.lat, rider.lng], { icon: entry.riderIcon }).addTo(entry.map).bindTooltip('Your rider');
        } else {
            entry.riderMarker.setLatLng([rider.lat, rider.lng]);
        }
    }
}

// Browser (Web Notification API) alerts on status change. Never requests
// permission automatically on page load - only in response to the person
// clicking the button, per the Notification API's own best practice.
function setupOrderNotifications(container) {
    if (!container) return { onStatusChange() {} };

    if (!('Notification' in window)) {
        container.innerHTML = '';
        return { onStatusChange() {} };
    }

    function renderButton() {
        if (Notification.permission === 'granted') {
            container.innerHTML = `<p class="notify-status"><i class="fas fa-bell"></i> We'll notify you here when your order status changes.</p>`;
        } else if (Notification.permission === 'denied') {
            container.innerHTML = `<p class="notify-status notify-status-muted"><i class="fas fa-bell-slash"></i> Notifications are blocked - enable them in your browser settings to get alerts.</p>`;
        } else {
            container.innerHTML = `<button type="button" id="notify-me-btn" class="btn btn-outline"><i class="fas fa-bell"></i> Notify Me on Updates</button>`;
            document.getElementById('notify-me-btn').addEventListener('click', async () => {
                try { await Notification.requestPermission(); } catch (e) { /* ignore */ }
                renderButton();
            });
        }
    }
    renderButton();

    let lastStatus = null;
    return {
        onStatusChange(order) {
            if (lastStatus === null) { lastStatus = order.status; return; } // skip the initial load
            if (order.status === lastStatus) return;
            lastStatus = order.status;
            if (Notification.permission !== 'granted') return;
            const labels = TRACKER_STATUS_LABELS[order.orderType] || TRACKER_STATUS_LABELS['Takeaway'];
            const text = order.status === 'Cancelled' ? 'Your order was cancelled.' : (labels[order.status] || order.status);
            new Notification('Dinely', { body: `Order ${order.orderId}: ${text}`, icon: 'images/logo.png' });
        },
    };
}

// Subscribes to live updates for one order: WebSocket push is the primary
// channel (instant), with a slow 20s poll running alongside as a safety
// net in case the socket never connects or drops (offline, ad blocker,
// flaky network) - so the tracker still stays eventually-consistent either
// way. Returns an unsubscribe function.
function subscribeOrderLive(orderId, onUpdate) {
    let socket = null;

    async function pollOnce() {
        try {
            const res = await fetch(`${API_BASE}/api/orders/${orderId}`);
            if (!res.ok) return;
            onUpdate(await res.json());
        } catch (err) {
            // silently skip - the next tick (or a socket push) will retry
        }
    }

    pollOnce();

    if (typeof io === 'function') {
        socket = io();
        socket.on('connect', () => socket.emit('subscribe_order', { orderId }));
        socket.on('order_status', (order) => {
            if (order.orderId === orderId) onUpdate(order);
        });
    }

    const pollTimer = setInterval(pollOnce, 20000);
    return function unsubscribe() {
        clearInterval(pollTimer);
        if (socket) socket.disconnect();
    };
}

// --- STATE ---
let menuItems = [];               // populated from GET /api/menu
let cart = JSON.parse(localStorage.getItem('cart')) || [];
let customerPhone = localStorage.getItem('customerPhone') || '';
let orderType = localStorage.getItem('orderType') || 'Takeaway';
let deliveryAddress = localStorage.getItem('deliveryAddress') || '';
let paymentMethod = localStorage.getItem('paymentMethod') || 'Cash on Delivery';

function saveCart() {
    localStorage.setItem('cart', JSON.stringify(cart));
}

function saveCustomerPhone(phone) {
    customerPhone = phone;
    localStorage.setItem('customerPhone', phone);
}

function saveOrderType(type) {
    orderType = type;
    localStorage.setItem('orderType', type);
}

function saveDeliveryAddress(address) {
    deliveryAddress = address;
    localStorage.setItem('deliveryAddress', address);
}

function savePaymentMethod(method) {
    paymentMethod = method;
    localStorage.setItem('paymentMethod', method);
}

function updateCartCount() {
    const totalItems = cart.reduce((sum, item) => sum + item.quantity, 0);
    const cartCount = document.getElementById('cart-count');
    if (cartCount) {
        cartCount.textContent = totalItems;
        cartCount.style.display = totalItems > 0 ? 'block' : 'none';
    }
}

function addToCart(item) {
    const existingItem = cart.find(cartItem => cartItem.id === item.id);
    if (existingItem) {
        existingItem.quantity += 1;
    } else {
        cart.push({ ...item, quantity: 1 });
    }
    saveCart();
    updateCartCount();
}

function removeFromCart(itemId) {
    const existingItem = cart.find(cartItem => cartItem.id === itemId);
    if (existingItem && existingItem.quantity > 1) {
        existingItem.quantity -= 1;
    } else {
        cart = cart.filter(cartItem => cartItem.id !== itemId);
    }
    saveCart();
    updateCartCount();
}

async function fetchMenu() {
    const res = await fetch(`${API_BASE}/api/menu`);
    if (!res.ok) throw new Error('Failed to load menu');
    return res.json();
}

async function submitOrder(cartItems) {
    const headers = { 'Content-Type': 'application/json' };
    const customerToken = getCustomerToken();
    if (customerToken) headers['X-Customer-Token'] = customerToken;

    const res = await fetch(`${API_BASE}/api/orders`, {
        method: 'POST',
        headers,
        body: JSON.stringify({
            items: cartItems.map(i => ({ id: i.id, quantity: i.quantity })),
            customerPhone: customerPhone || null,
            orderType: orderType,
            deliveryAddress: orderType === 'Delivery' ? deliveryAddress : null,
            paymentMethod: paymentMethod
        })
    });
    if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.error || 'Failed to place order');
    }
    return res.json();
}

async function fetchPaymentConfig() {
    try {
        const res = await fetch(`${API_BASE}/api/payment/config`);
        if (!res.ok) return { available: false, keyId: null };
        return res.json();
    } catch (err) {
        return { available: false, keyId: null };
    }
}

// Opens Razorpay's hosted Checkout modal for an order that already has a
// razorpayOrderId (from POST /api/orders or the payment/retry endpoint).
// On success it posts the signed callback to our backend for verification
// (never trusts the client-side callback alone) before moving on.
function openRazorpayCheckout(order, onDone) {
    if (!window.Razorpay) {
        alert('Could not load the payment gateway. Please check your connection and try again.');
        if (onDone) onDone();
        return;
    }
    const rzp = new Razorpay({
        key: order.razorpayKeyId,
        amount: order.razorpayAmount,
        currency: 'INR',
        name: 'Dinely',
        description: `Order ${order.orderId}`,
        order_id: order.razorpayOrderId,
        prefill: { contact: customerPhone || '' },
        theme: { color: '#163B2C' },
        handler: async function (response) {
            try {
                await fetch(`${API_BASE}/api/orders/${order.orderId}/payment/verify`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        razorpay_order_id: response.razorpay_order_id,
                        razorpay_payment_id: response.razorpay_payment_id,
                        razorpay_signature: response.razorpay_signature,
                    }),
                });
            } catch (err) {
                // Verification call didn't reach the server - whatever page
                // loads next will show the real payment status regardless.
            }
            if (onDone) onDone();
        },
        modal: {
            ondismiss: function () {
                // Closed without paying - order still exists as Payment
                // Pending, so nothing to clean up, just move on.
                if (onDone) onDone();
            },
        },
    });
    rzp.on('payment.failed', function () {
        if (onDone) onDone();
    });
    rzp.open();
}

async function previewSmartCoupon(cartItems) {
    const res = await fetch(`${API_BASE}/api/coupons/preview`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            items: cartItems.map(i => ({ id: i.id, quantity: i.quantity })),
            customerPhone: customerPhone || null
        })
    });
    if (!res.ok) return null;
    return res.json();
}

function couponBadgeHtml(coupon) {
    if (!coupon || !coupon.available) return '';
    const icon = coupon.couponType === 'FREE_ITEM' ? 'fa-gift' : 'fa-percent';
    return `
        <div class="coupon-badge">
            <i class="fas ${icon}"></i>
            <div>
                <strong>${coupon.title}</strong>
                <span>${coupon.description}</span>
            </div>
        </div>
    `;
}

function nutritionPanelHtml(nutrition) {
    if (!nutrition || nutrition.calories == null) return '';
    const fmt = (v, decimals = 0) => {
        if (v == null) return '\u2013';
        const n = Number(v);
        return decimals > 0 ? n.toFixed(decimals).replace(/\.0$/, '') : Math.round(n);
    };
    return `
        <div class="nutrition-panel">
            <div class="nutrition-panel-head">
                <span><i class="fas fa-leaf"></i> Nutrition Facts</span>
                <span class="nutrition-serving">per serving</span>
            </div>
            <div class="nutrition-cal-row">
                <span class="nutrition-cal-label"><i class="fas fa-fire"></i> Calories</span>
                <span class="nutrition-cal-value">${fmt(nutrition.calories)}</span>
            </div>
            <div class="nutrition-grid">
                <div class="nutri-stat">
                    <span class="nutri-value">${fmt(nutrition.protein)}<span class="nutri-unit">g</span></span>
                    <span class="nutri-label">Protein</span>
                </div>
                <div class="nutri-stat">
                    <span class="nutri-value">${fmt(nutrition.carbs)}<span class="nutri-unit">g</span></span>
                    <span class="nutri-label">Carbs</span>
                </div>
                <div class="nutri-stat">
                    <span class="nutri-value">${fmt(nutrition.fat)}<span class="nutri-unit">g</span></span>
                    <span class="nutri-label">Fat</span>
                </div>
                <div class="nutri-stat">
                    <span class="nutri-value">${fmt(nutrition.sugar)}<span class="nutri-unit">g</span></span>
                    <span class="nutri-label">Sugar</span>
                </div>
                <div class="nutri-stat">
                    <span class="nutri-value">${fmt(nutrition.sodium)}<span class="nutri-unit">mg</span></span>
                    <span class="nutri-label">Sodium</span>
                </div>
            </div>
        </div>
    `;
}

function smartCouponResultHtml(coupon) {
    if (!coupon || !coupon.available) return '';
    const icon = coupon.couponType === 'FREE_ITEM' ? 'fa-gift' : 'fa-percent';
    return `
        <div class="smart-coupon-result">
            <div class="smart-coupon-result-header">
                <i class="fas ${icon}"></i>
                <h3>Smart Coupon Unlocked: ${coupon.title}</h3>
            </div>
            <p class="smart-coupon-result-desc">${coupon.description}</p>
            <p class="smart-coupon-result-reason">${coupon.reason}</p>
        </div>
    `;
}

// --- MENU PAGE LOGIC ---
if (document.getElementById('menu-page')) {
    document.addEventListener('DOMContentLoaded', async () => {
        const menuGrid = document.getElementById('menu-grid');
        const searchBar = document.getElementById('search-bar');
        const sortSelect = document.getElementById('sort-select');
        const categoryButtonsContainer = document.getElementById('category-buttons');
        const cartModal = document.getElementById('cart-modal');
        const closeModalBtn = document.getElementById('close-modal-btn');
        const cartBtnFixed = document.getElementById('cart-btn');
        const cartItemsContainer = document.getElementById('cart-items');
        const cartSubtotal = document.getElementById('cart-subtotal');
        const buyBtn = document.getElementById('buy-btn');
        const phoneInput = document.getElementById('customer-phone-input');
        const couponPreviewEl = document.getElementById('coupon-preview');
        const orderTypeToggle = document.getElementById('order-type-toggle');
        const deliveryAddressField = document.getElementById('delivery-address-field');
        const deliveryAddressInput = document.getElementById('delivery-address-input');
        const paymentMethodOptions = document.getElementById('payment-method-options');
        const paymentGatewayNote = document.getElementById('payment-gateway-note');
        let paymentGatewayAvailable = false;

        function renderMenu() {
            const searchTerm = searchBar.value.toLowerCase();
            const selectedCategory = categoryButtonsContainer.querySelector('.active').dataset.category;
            const sortValue = sortSelect.value;

            let filteredItems = menuItems.filter(item => {
                const nameMatch = item.name.toLowerCase().includes(searchTerm);
                const descriptionMatch = item.description.toLowerCase().includes(searchTerm);
                const categoryMatch = selectedCategory === 'All' || item.category === selectedCategory || item.tags.includes(selectedCategory);
                return (nameMatch || descriptionMatch) && categoryMatch;
            });

            filteredItems.sort((a, b) => {
                if (sortValue === 'name-asc') return a.name.localeCompare(b.name);
                if (sortValue === 'name-desc') return b.name.localeCompare(a.name);
                if (sortValue === 'price-asc') return a.price - b.price;
                if (sortValue === 'price-desc') return b.price - a.price;
            });

            menuGrid.innerHTML = filteredItems.length === 0 ? '<p style="text-align: center; width: 100%; color: #6E6455; padding: 2rem; font-size: 1.05rem;"><i class="fas fa-search" style="margin-right:0.5rem;"></i>No items found matching your criteria.</p>' : '';

            filteredItems.forEach(item => {
                const card = document.createElement('div');
                card.className = 'menu-card';
                card.innerHTML = `
                    <div class="menu-card-image">
                        <img src="images/${item.imageUrl}" alt="${item.name}" onerror="this.src='https://placehold.co/400x300/e0e6e9/34495e?text=${item.name.replace(/\s/g, '+')}';">
                        <span class="veg-mark" title="100% Vegetarian"><span class="veg-dot"></span></span>
                        <span class="price-badge">\u20b9${item.price}</span>
                    </div>
                    <div class="menu-card-content">
                        <div class="menu-card-top">
                            <h3>${item.name}</h3>
                            <div class="tags">${item.tags.join(' / ')}</div>
                        </div>
                        <p>${item.description}</p>
                        ${nutritionPanelHtml(item.nutrition)}
                        <div class="item-actions">
                            <div class="quantity-control">
                                <button class="quantity-btn decrease-qty" data-id="${item.id}">-</button>
                                <span class="item-qty" data-id="${item.id}">
                                    ${(cart.find(cartItem => cartItem.id === item.id)?.quantity) || 0}
                                </span>
                                <button class="quantity-btn increase-qty" data-id="${item.id}">+</button>
                            </div>
                            <button class="add-to-cart-btn" data-id="${item.id}"><i class="fas fa-cart-plus"></i> Add</button>
                        </div>
                    </div>
                `;
                menuGrid.appendChild(card);
            });
        }

        function renderCartModal() {
            cartItemsContainer.innerHTML = '';
            let subtotal = 0;
            if (cart.length === 0) {
                cartItemsContainer.innerHTML = '<p style="text-align: center; color: #6E6455;">Your cart is empty.</p>';
                cartSubtotal.textContent = '\u20b90.00';
            } else {
                cart.forEach(item => {
                    subtotal += item.price * item.quantity;
                    const cartItemEl = document.createElement('div');
                    cartItemEl.className = 'cart-item';
                    cartItemEl.innerHTML = `
                        <div class="cart-item-info">
                            <img src="images/${item.imageUrl}" alt="${item.name}">
                            <div>
                                <span class="cart-item-name">${item.name}</span>
                                <span class="cart-item-price">\u20b9${item.price}</span>
                            </div>
                        </div>
                        <div class="cart-item-actions">
                            <button class="quantity-btn decrease-qty" data-id="${item.id}">-</button>
                            <span>${item.quantity}</span>
                            <button class="quantity-btn increase-qty" data-id="${item.id}">+</button>
                        </div>
                    `;
                    cartItemsContainer.appendChild(cartItemEl);
                });
                cartSubtotal.textContent = `\u20b9${subtotal.toFixed(2)}`;
            }
            refreshCouponPreview();
        }

        let couponPreviewTimer = null;
        function refreshCouponPreview() {
            if (!couponPreviewEl) return;
            if (cart.length === 0) {
                couponPreviewEl.style.display = 'none';
                couponPreviewEl.innerHTML = '';
                return;
            }
            clearTimeout(couponPreviewTimer);
            couponPreviewTimer = setTimeout(async () => {
                try {
                    const coupon = await previewSmartCoupon(cart);
                    if (coupon && coupon.available) {
                        couponPreviewEl.innerHTML = couponBadgeHtml(coupon);
                        couponPreviewEl.style.display = 'block';
                    } else {
                        couponPreviewEl.style.display = 'none';
                        couponPreviewEl.innerHTML = '';
                    }
                } catch (err) {
                    couponPreviewEl.style.display = 'none';
                    couponPreviewEl.innerHTML = '';
                }
            }, 300);
        }

        searchBar.addEventListener('input', renderMenu);
        sortSelect.addEventListener('change', renderMenu);
        categoryButtonsContainer.addEventListener('click', (e) => {
            if (e.target.classList.contains('category-btn')) {
                categoryButtonsContainer.querySelectorAll('.category-btn').forEach(btn => btn.classList.remove('active'));
                e.target.classList.add('active');
                renderMenu();
            }
        });

        menuGrid.addEventListener('click', (e) => {
            const target = e.target;
            const id = parseInt(target.dataset.id);
            const item = menuItems.find(i => i.id === id);

            if (item) {
                if (target.classList.contains('add-to-cart-btn') || target.classList.contains('increase-qty')) {
                    addToCart(item);
                    const qtySpan = menuGrid.querySelector(`.item-qty[data-id="${id}"]`);
                    if (qtySpan) {
                        qtySpan.textContent = (parseInt(qtySpan.textContent) || 0) + 1;
                    }
                } else if (target.classList.contains('decrease-qty')) {
                    const currentQty = cart.find(cartItem => cartItem.id === id)?.quantity || 0;
                    if (currentQty > 0) {
                        removeFromCart(id);
                        const qtySpan = menuGrid.querySelector(`.item-qty[data-id="${id}"]`);
                        if (qtySpan) {
                            qtySpan.textContent = currentQty - 1;
                        }
                    }
                }
            }
        });

        function syncOrderTypeUI() {
            if (!orderTypeToggle) return;
            orderTypeToggle.querySelectorAll('.order-type-btn').forEach((btn) => {
                btn.classList.toggle('active', btn.dataset.type === orderType);
            });
            if (deliveryAddressField) {
                deliveryAddressField.style.display = orderType === 'Delivery' ? 'block' : 'none';
            }
        }

        function syncPaymentMethodUI() {
            if (!paymentMethodOptions) return;
            const radio = paymentMethodOptions.querySelector(`input[value="${paymentMethod}"]`);
            if (radio) radio.checked = true;
            if (paymentGatewayNote) {
                const isOnline = paymentMethod === 'UPI' || paymentMethod === 'Card';
                if (isOnline && paymentGatewayAvailable) {
                    paymentGatewayNote.innerHTML = '<i class="fas fa-circle-info"></i> You\'ll be taken to a secure Razorpay checkout after placing your order.';
                    paymentGatewayNote.style.display = 'block';
                } else if (isOnline && !paymentGatewayAvailable) {
                    paymentGatewayNote.innerHTML = '<i class="fas fa-circle-info"></i> Online payment isn\'t set up on this server yet - you\'ll settle up at the counter instead.';
                    paymentGatewayNote.style.display = 'block';
                } else {
                    paymentGatewayNote.style.display = 'none';
                }
            }
        }

        cartBtnFixed.addEventListener('click', () => {
            cartModal.classList.add('open');
            if (phoneInput) phoneInput.value = customerPhone;
            if (deliveryAddressInput) deliveryAddressInput.value = deliveryAddress;
            syncOrderTypeUI();
            syncPaymentMethodUI();
            renderCartModal();
        });

        if (phoneInput) {
            phoneInput.value = customerPhone;
            phoneInput.addEventListener('input', () => {
                saveCustomerPhone(phoneInput.value.trim());
                refreshCouponPreview();
            });
        }

        if (orderTypeToggle) {
            orderTypeToggle.addEventListener('click', (e) => {
                const btn = e.target.closest('.order-type-btn');
                if (!btn) return;
                saveOrderType(btn.dataset.type);
                syncOrderTypeUI();
            });
        }

        if (deliveryAddressInput) {
            deliveryAddressInput.addEventListener('input', () => {
                saveDeliveryAddress(deliveryAddressInput.value.trim());
            });
        }

        if (paymentMethodOptions) {
            paymentMethodOptions.addEventListener('change', (e) => {
                if (e.target.name === 'payment-method') {
                    savePaymentMethod(e.target.value);
                    syncPaymentMethodUI();
                }
            });
        }

        closeModalBtn.addEventListener('click', () => {
            cartModal.classList.remove('open');
        });

        document.getElementById('continue-shopping-btn').addEventListener('click', () => {
            cartModal.classList.remove('open');
        });

        cartItemsContainer.addEventListener('click', (e) => {
            const id = parseInt(e.target.dataset.id);
            if (e.target.classList.contains('increase-qty')) {
                const item = menuItems.find(i => i.id === id);
                if (item) {
                    addToCart(item);
                    renderCartModal();
                }
            } else if (e.target.classList.contains('decrease-qty')) {
                removeFromCart(id);
                renderCartModal();
            }
        });

        buyBtn.addEventListener('click', async (e) => {
            if (cart.length === 0) return;
            e.preventDefault();

            if (orderType === 'Delivery' && !deliveryAddress) {
                alert('Please enter a delivery address to place a delivery order.');
                if (deliveryAddressInput) deliveryAddressInput.focus();
                return;
            }

            buyBtn.textContent = 'Placing order...';
            try {
                const order = await submitOrder(cart);
                sessionStorage.setItem('lastOrderId', order.orderId);
                cart = [];
                saveCart();

                if (order.razorpayOrderId && order.razorpayKeyId) {
                    buyBtn.textContent = 'Opening secure payment...';
                    openRazorpayCheckout(order, () => { window.location.href = 'bill.html'; });
                } else {
                    window.location.href = 'bill.html';
                }
            } catch (err) {
                alert(err.message || 'Something went wrong placing your order.');
                buyBtn.textContent = 'Buy';
            }
        });

        // Initial load: fetch menu from the backend, then render.
        try {
            menuItems = await fetchMenu();
        } catch (err) {
            menuGrid.innerHTML = '<p style="text-align:center;width:100%;color:#A63A2D;padding:2rem;"><i class="fas fa-triangle-exclamation" style="margin-right:0.5rem;"></i>Could not load the menu. Is the backend server running?</p>';
        }
        updateCartCount();
        renderMenu();
        fetchPaymentConfig().then((config) => {
            paymentGatewayAvailable = config.available;
            syncPaymentMethodUI();
        });
        syncOrderTypeUI();
        syncPaymentMethodUI();
        if (deliveryAddressInput) deliveryAddressInput.value = deliveryAddress;
    });
}

// --- BILL PAGE LOGIC ---
if (document.getElementById('purchased-page')) {
    document.addEventListener('DOMContentLoaded', async () => {
        const orderDetailsContainer = document.getElementById('order-details-container');
        const trackerContainer = document.getElementById('order-status-tracker');
        const mapContainer = document.getElementById('order-delivery-map');
        const notifyContainer = document.getElementById('order-notify-box');
        const params = new URLSearchParams(window.location.search);
        const orderId = params.get('order') || sessionStorage.getItem('lastOrderId');

        // --- Live order-status tracker ---------------------------------
        // The kitchen/delivery status is set by the admin panel
        // (Pending -> Preparing -> Ready -> Completed, or Cancelled).
        // renderTracker/renderDeliveryMap/setupOrderNotifications/
        // subscribeOrderLive are shared with track.html - see their
        // definitions near the top of this file.
        let unsubscribeLive = null;

        function orderMetaHtml(order) {
            const typeIcon = { 'Dine-in': 'fa-utensils', 'Takeaway': 'fa-bag-shopping', 'Delivery': 'fa-motorcycle' }[order.orderType] || 'fa-bag-shopping';
            const paymentIcon = { 'Cash on Delivery': 'fa-money-bill-wave', 'UPI': 'fa-mobile-screen-button', 'Card': 'fa-credit-card' }[order.paymentMethod] || 'fa-wallet';
            const paymentChipClass = { Paid: 'payment-chip-paid', Pending: 'payment-chip-pending', Failed: 'payment-chip-failed', 'Not Required': 'payment-chip-muted' }[order.paymentStatus] || 'payment-chip-muted';
            let html = `
                <p><i class="fas ${typeIcon}"></i> <strong>Order Type:</strong> ${order.orderType}</p>
                <p><i class="fas ${paymentIcon}"></i> <strong>Payment Method:</strong> ${order.paymentMethod}
                    <span class="payment-chip ${paymentChipClass}">${order.paymentStatus}</span>
                </p>
            `;
            if (order.orderType === 'Delivery' && order.deliveryAddress) {
                html += `<p><i class="fas fa-location-dot"></i> <strong>Delivering to:</strong> ${order.deliveryAddress}</p>`;
            }
            if (order.paymentMethod !== 'Cash on Delivery' && (order.paymentStatus === 'Pending' || order.paymentStatus === 'Failed')) {
                html += `
                    <div class="pay-now-block">
                        <p class="pay-now-note"><i class="fas fa-triangle-exclamation"></i> ${order.paymentStatus === 'Failed' ? 'Your last payment attempt failed.' : 'Payment was not completed.'}</p>
                        <button type="button" id="pay-now-btn" class="btn btn-primary" data-order-id="${order.orderId}"><i class="fas fa-lock"></i> Pay Now</button>
                    </div>
                `;
            }
            return html;
        }

        async function retryPayment(orderId, btn) {
            btn.disabled = true;
            btn.textContent = 'Opening secure payment...';
            try {
                const res = await fetch(`${API_BASE}/api/orders/${orderId}/payment/retry`, { method: 'POST' });
                const order = await res.json();
                if (!res.ok) throw new Error(order.error || 'Could not start payment.');
                openRazorpayCheckout(order, () => renderPurchasedPage());
            } catch (err) {
                alert(err.message || 'Could not start payment.');
                btn.disabled = false;
                btn.innerHTML = '<i class="fas fa-lock"></i> Pay Now';
            }
        }

        function digitalBillHtml(orderId) {
            return `
                <div class="digital-bill">
                    <div class="digital-bill-header">
                        <i class="fas fa-file-invoice"></i>
                        <h3>Digital Bill (GST Invoice)</h3>
                    </div>
                    <div id="invoice-summary" class="invoice-summary">
                        <p class="invoice-loading">Preparing your GST breakdown&hellip;</p>
                    </div>
                    <div class="digital-bill-actions">
                        <a class="btn btn-primary" id="download-invoice-btn"
                           href="${API_BASE}/api/orders/${orderId}/invoice" target="_blank" rel="noopener">
                            <i class="fas fa-download"></i> Download Invoice (PDF)
                        </a>
                        <button type="button" class="btn btn-outline" id="toggle-email-btn">
                            <i class="fas fa-envelope"></i> Email Invoice
                        </button>
                    </div>
                    <form id="email-invoice-form" class="email-invoice-form" style="display:none;">
                        <input type="email" id="invoice-email-input" placeholder="you@example.com" required>
                        <button type="submit" class="btn btn-primary"><i class="fas fa-paper-plane"></i> Send</button>
                    </form>
                    <p id="email-invoice-status" class="email-invoice-status"></p>
                </div>
            `;
        }

        async function loadInvoiceSummary(orderId) {
            const summaryEl = document.getElementById('invoice-summary');
            try {
                const res = await fetch(`${API_BASE}/api/orders/${orderId}/invoice/summary`);
                if (!res.ok) throw new Error('failed');
                const b = await res.json();

                let rows = `
                    <div class="invoice-row"><span>Subtotal</span><span>\u20b9${b.subtotal.toFixed(2)}</span></div>
                `;
                if (b.discount) {
                    rows += `
                        <div class="invoice-row invoice-row-discount">
                            <span>${b.discountLabel}</span><span>-\u20b9${b.discount.toFixed(2)}</span>
                        </div>
                    `;
                }
                rows += `
                    <div class="invoice-row"><span>Taxable Value</span><span>\u20b9${b.taxableValue.toFixed(2)}</span></div>
                    <div class="invoice-row"><span>CGST @ ${b.cgstRate}%</span><span>\u20b9${b.cgst.toFixed(2)}</span></div>
                    <div class="invoice-row"><span>SGST @ ${b.sgstRate}%</span><span>\u20b9${b.sgst.toFixed(2)}</span></div>
                    <div class="invoice-row invoice-row-total"><span>Grand Total</span><span>\u20b9${b.netPayable.toFixed(2)}</span></div>
                `;
                if (b.freeItemNote) {
                    rows += `<p class="invoice-free-note"><i class="fas fa-gift"></i> ${b.freeItemNote}</p>`;
                }
                summaryEl.innerHTML = rows;
            } catch (err) {
                summaryEl.innerHTML = '<p class="invoice-loading">GST breakdown unavailable right now.</p>';
            }
        }

        function wireDigitalBill(orderId) {
            const toggleBtn = document.getElementById('toggle-email-btn');
            const form = document.getElementById('email-invoice-form');
            const status = document.getElementById('email-invoice-status');

            toggleBtn.addEventListener('click', () => {
                form.style.display = form.style.display === 'none' ? 'flex' : 'none';
            });

            form.addEventListener('submit', async (e) => {
                e.preventDefault();
                const email = document.getElementById('invoice-email-input').value.trim();
                if (!email) return;

                status.textContent = 'Sending...';
                status.className = 'email-invoice-status';
                try {
                    const res = await fetch(`${API_BASE}/api/orders/${orderId}/invoice/email`, {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ email }),
                    });
                    const data = await res.json();
                    if (!res.ok) throw new Error(data.error || 'Could not send email.');
                    status.textContent = `Invoice sent to ${email}.`;
                    status.classList.add('email-invoice-status-success');
                } catch (err) {
                    status.textContent = err.message;
                    status.classList.add('email-invoice-status-error');
                }
            });

            loadInvoiceSummary(orderId);
        }

        async function renderPurchasedPage() {
            if (!orderId) {
                orderDetailsContainer.innerHTML = '<p>No recent orders found.</p>';
                return;
            }
            try {
                const res = await fetch(`${API_BASE}/api/orders/${orderId}`);
                if (!res.ok) throw new Error('not found');
                const order = await res.json();

                orderDetailsContainer.innerHTML = `
                    <p><strong>Order ID:</strong> ${order.orderId}</p>
                    <p><strong>Date & Time:</strong> ${order.orderDate}</p>
                    <p><strong>Total Bill:</strong> <span class="price">\u20b9${order.totalBill.toFixed(2)}</span></p>
                    ${orderMetaHtml(order)}
                    <div class="purchased-items">
                        <h3>Order Items:</h3>
                        ${order.items.map(item => `
                            <div class="purchased-item">
                                <span>${item.name}</span>
                                <span>${item.quantity} x \u20b9${item.price}</span>
                            </div>
                        `).join('')}
                    </div>
                    ${smartCouponResultHtml(order.smartCoupon)}
                    ${digitalBillHtml(order.orderId)}
                `;

                renderTracker(order, trackerContainer);
                renderDeliveryMap(order, mapContainer);
                const notifier = setupOrderNotifications(notifyContainer);
                notifier.onStatusChange(order);
                if (unsubscribeLive) unsubscribeLive();
                unsubscribeLive = subscribeOrderLive(order.orderId, (updated) => {
                    renderTracker(updated, trackerContainer);
                    renderDeliveryMap(updated, mapContainer);
                    notifier.onStatusChange(updated);
                });
                wireDigitalBill(order.orderId);

                const payNowBtn = document.getElementById('pay-now-btn');
                if (payNowBtn) {
                    payNowBtn.addEventListener('click', () => retryPayment(payNowBtn.dataset.orderId, payNowBtn));
                }
            } catch (err) {
                orderDetailsContainer.innerHTML = '<p>No recent orders found.</p>';
            }
        }

        renderPurchasedPage();
    });
}

// ---------------------------------------------------------------------------
// TRACK ORDER PAGE LOGIC - public "Track My Order" lookup (track.html).
// No login required: anyone with an order ID can look it up, same as the
// bill page does right after checkout. Reuses the shared tracker/map/
// notification/subscription functions defined near the top of this file.
// ---------------------------------------------------------------------------
if (document.getElementById('track-page')) {
    document.addEventListener('DOMContentLoaded', () => {
        const form = document.getElementById('track-search-form');
        const input = document.getElementById('track-order-input');
        const errorEl = document.getElementById('track-search-error');
        const resultEl = document.getElementById('track-result');
        const summaryEl = document.getElementById('track-order-summary');
        const trackerContainer = document.getElementById('order-status-tracker');
        const mapContainer = document.getElementById('order-delivery-map');
        const notifyContainer = document.getElementById('order-notify-box');

        let unsubscribeLive = null;

        function orderTypeIcon(order) {
            return { 'Dine-in': 'fa-utensils', 'Takeaway': 'fa-bag-shopping', 'Delivery': 'fa-motorcycle' }[order.orderType] || 'fa-bag-shopping';
        }

        function renderSummary(order) {
            summaryEl.innerHTML = `
                <p><strong>Order ID:</strong> ${order.orderId}</p>
                <p><strong>Placed:</strong> ${order.orderDate}</p>
                <p><i class="fas ${orderTypeIcon(order)}"></i> <strong>Order Type:</strong> ${order.orderType}</p>
                ${order.orderType === 'Delivery' && order.deliveryAddress ? `<p><i class="fas fa-location-dot"></i> <strong>Delivering to:</strong> ${order.deliveryAddress}</p>` : ''}
                <p><strong>Total:</strong> <span class="price">\u20b9${order.totalBill.toFixed(2)}</span></p>
                <div class="purchased-items">
                    ${order.items.map(item => `
                        <div class="purchased-item">
                            <span>${item.name}</span>
                            <span>${item.quantity} x \u20b9${item.price}</span>
                        </div>
                    `).join('')}
                </div>
            `;
        }

        async function trackOrder(orderId) {
            errorEl.textContent = '';
            resultEl.style.display = 'none';
            if (unsubscribeLive) { unsubscribeLive(); unsubscribeLive = null; }

            try {
                const res = await fetch(`${API_BASE}/api/orders/${encodeURIComponent(orderId)}`);
                if (!res.ok) throw new Error("We couldn't find an order with that ID. Double-check it and try again.");
                const order = await res.json();

                resultEl.style.display = 'block';
                renderSummary(order);
                renderTracker(order, trackerContainer);
                renderDeliveryMap(order, mapContainer);
                const notifier = setupOrderNotifications(notifyContainer);
                notifier.onStatusChange(order);

                unsubscribeLive = subscribeOrderLive(order.orderId, (updated) => {
                    renderSummary(updated);
                    renderTracker(updated, trackerContainer);
                    renderDeliveryMap(updated, mapContainer);
                    notifier.onStatusChange(updated);
                });

                const url = new URL(window.location);
                url.searchParams.set('order', order.orderId);
                window.history.replaceState({}, '', url);
            } catch (err) {
                errorEl.textContent = err.message || 'Something went wrong looking up that order.';
            }
        }

        form.addEventListener('submit', (e) => {
            e.preventDefault();
            const orderId = input.value.trim();
            if (orderId) trackOrder(orderId);
        });

        const prefill = new URLSearchParams(window.location.search).get('order');
        if (prefill) {
            input.value = prefill;
            trackOrder(prefill);
        }
    });
}

// ---------------------------------------------------------------------------
// MOBILE NAV TOGGLE - present on every page
// ---------------------------------------------------------------------------
document.addEventListener('DOMContentLoaded', () => {
    const navToggle = document.getElementById('nav-toggle');
    const navLinks = document.getElementById('nav-links');
    if (!navToggle || !navLinks) return;

    navToggle.addEventListener('click', () => {
        navLinks.classList.toggle('open');
    });

    navLinks.querySelectorAll('.nav-link').forEach(link => {
        link.addEventListener('click', () => navLinks.classList.remove('open'));
    });
});

// ---------------------------------------------------------------------------
// AI MENU ASSISTANT (Gemini, via POST /api/chat) - present on every page
// ---------------------------------------------------------------------------
document.addEventListener('DOMContentLoaded', () => {
    const chatBtn = document.getElementById('chat-btn');
    const chatModal = document.getElementById('chat-modal');
    const chatCloseBtn = document.getElementById('chat-close-btn');
    const chatForm = document.getElementById('chat-form');
    const chatInput = document.getElementById('chat-input');
    const chatMessages = document.getElementById('chat-messages');

    if (!chatBtn || !chatModal) return; // widget not on this page

    let history = [];

    function appendMessage(role, text) {
        const bubble = document.createElement('div');
        bubble.className = `chat-bubble ${role === 'user' ? 'chat-bubble-user' : 'chat-bubble-model'}`;
        bubble.textContent = text;
        chatMessages.appendChild(bubble);
        chatMessages.scrollTop = chatMessages.scrollHeight;
        return bubble;
    }

    chatBtn.addEventListener('click', () => {
        chatModal.classList.add('open');
        if (chatMessages.children.length === 0) {
            appendMessage('model', "Hi! I'm the Dinely AI assistant. Ask me for recommendations, e.g. \"What's a good light dinner under \u20b9200?\"");
        }
        chatInput.focus();
    });

    chatCloseBtn.addEventListener('click', () => {
        chatModal.classList.remove('open');
    });

    chatForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        const message = chatInput.value.trim();
        if (!message) return;

        appendMessage('user', message);
        chatInput.value = '';
        const thinkingBubble = appendMessage('model', 'Thinking...');

        try {
            const res = await fetch(`${API_BASE}/api/chat`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ message, history })
            });
            const data = await res.json();
            if (!res.ok) throw new Error(data.error || 'Something went wrong.');

            thinkingBubble.textContent = data.reply;
            history.push({ role: 'user', text: message });
            history.push({ role: 'model', text: data.reply });
        } catch (err) {
            thinkingBubble.textContent = `\u26a0\ufe0f ${err.message}`;
        }
    });
});

// ---------------------------------------------------------------------------
// CUSTOMER LOGIN - present on every customer-facing page
// ---------------------------------------------------------------------------
// Session token lives in localStorage (so it survives page navigation and
// refreshes, same as the cart) and is sent as X-Customer-Token on requests
// that need it. Logging in is entirely optional - guest checkout with just
// a phone number still works exactly as before.

function getCustomerToken() {
    return localStorage.getItem('customerToken') || '';
}

function saveCustomerSession(token, customer) {
    localStorage.setItem('customerToken', token);
    localStorage.setItem('customerProfile', JSON.stringify(customer));
}

function clearCustomerSession() {
    localStorage.removeItem('customerToken');
    localStorage.removeItem('customerProfile');
}

function getCachedCustomerProfile() {
    try {
        return JSON.parse(localStorage.getItem('customerProfile'));
    } catch {
        return null;
    }
}

document.addEventListener('DOMContentLoaded', () => {
    const navLink = document.getElementById('account-nav-link');
    const navLabel = document.getElementById('account-nav-label');
    const modal = document.getElementById('account-modal');
    if (!navLink || !modal) return; // widget not on this page

    const closeBtn = document.getElementById('account-close-btn');
    const authView = document.getElementById('account-auth-view');
    const profileView = document.getElementById('account-profile-view');

    const tabs = modal.querySelectorAll('.account-tab');
    const loginForm = document.getElementById('account-login-form');
    const signupForm = document.getElementById('account-signup-form');
    const loginError = document.getElementById('account-login-error');
    const signupError = document.getElementById('account-signup-error');

    const profileName = document.getElementById('account-profile-name');
    const profilePhone = document.getElementById('account-profile-phone');
    const ordersList = document.getElementById('account-orders-list');
    const logoutBtn = document.getElementById('account-logout-btn');

    function isLoggedIn() {
        return !!getCustomerToken();
    }

    function refreshNavLabel() {
        const profile = getCachedCustomerProfile();
        navLabel.textContent = (isLoggedIn() && profile) ? profile.name.split(' ')[0] : 'Login';
    }

    function switchTab(tabName) {
        tabs.forEach(t => t.classList.toggle('active', t.dataset.tab === tabName));
        loginForm.classList.toggle('account-form-hidden', tabName !== 'login');
        signupForm.classList.toggle('account-form-hidden', tabName !== 'signup');
        loginError.textContent = '';
        signupError.textContent = '';
    }

    async function loadOrderHistory() {
        ordersList.innerHTML = '<p class="account-order-empty">Loading your orders...</p>';
        try {
            const res = await fetch(`${API_BASE}/api/customers/me/orders`, {
                headers: { 'X-Customer-Token': getCustomerToken() }
            });
            if (!res.ok) throw new Error();
            const orders = await res.json();
            if (!orders.length) {
                ordersList.innerHTML = '<p class="account-order-empty">No orders yet - your first order will show up here.</p>';
                return;
            }
            ordersList.innerHTML = orders.map(o => `
                <a class="account-order-card" href="bill.html?order=${encodeURIComponent(o.orderId)}">
                    <div class="account-order-card-main">
                        <span class="account-order-card-id">${o.orderId}</span>
                        <span class="account-order-card-date">${o.orderDate}</span>
                    </div>
                    <div class="account-order-card-main" style="align-items:flex-end;">
                        <span class="account-order-card-total">\u20b9${o.totalBill.toFixed(2)}</span>
                        <span class="account-order-card-status">${o.status}</span>
                    </div>
                </a>
            `).join('');
        } catch {
            ordersList.innerHTML = '<p class="account-order-empty">Couldn\'t load your orders right now.</p>';
        }
    }

    function showProfileView() {
        const profile = getCachedCustomerProfile();
        if (!profile) return;
        profileName.textContent = profile.name;
        profilePhone.textContent = profile.phone;
        authView.classList.add('account-form-hidden');
        profileView.classList.remove('account-form-hidden');
        loadOrderHistory();
    }

    function showAuthView() {
        profileView.classList.add('account-form-hidden');
        authView.classList.remove('account-form-hidden');
        switchTab('login');
    }

    function openModal() {
        modal.classList.add('open');
        if (isLoggedIn()) showProfileView(); else showAuthView();
    }

    navLink.addEventListener('click', (e) => {
        e.preventDefault();
        openModal();
    });

    closeBtn.addEventListener('click', () => modal.classList.remove('open'));
    modal.addEventListener('click', (e) => {
        if (e.target === modal) modal.classList.remove('open');
    });

    tabs.forEach(tab => tab.addEventListener('click', () => switchTab(tab.dataset.tab)));

    loginForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        loginError.textContent = '';
        const phone = document.getElementById('login-phone').value.trim();
        const password = document.getElementById('login-password').value;
        try {
            const res = await fetch(`${API_BASE}/api/customers/login`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ phone, password })
            });
            const data = await res.json();
            if (!res.ok) throw new Error(data.error || 'Login failed.');
            saveCustomerSession(data.token, data.customer);
            saveCustomerPhone(data.customer.phone); // so checkout/coupons recognise them too
            refreshNavLabel();
            loginForm.reset();
            showProfileView();
        } catch (err) {
            loginError.textContent = err.message;
        }
    });

    signupForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        signupError.textContent = '';
        const name = document.getElementById('signup-name').value.trim();
        const phone = document.getElementById('signup-phone').value.trim();
        const email = document.getElementById('signup-email').value.trim();
        const password = document.getElementById('signup-password').value;
        try {
            const res = await fetch(`${API_BASE}/api/customers/register`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ name, phone, email: email || null, password })
            });
            const data = await res.json();
            if (!res.ok) throw new Error(data.error || 'Could not create account.');
            saveCustomerSession(data.token, data.customer);
            saveCustomerPhone(data.customer.phone);
            refreshNavLabel();
            signupForm.reset();
            showProfileView();
        } catch (err) {
            signupError.textContent = err.message;
        }
    });

    logoutBtn.addEventListener('click', async () => {
        try {
            await fetch(`${API_BASE}/api/customers/logout`, {
                method: 'POST',
                headers: { 'X-Customer-Token': getCustomerToken() }
            });
        } catch {
            // best-effort - clear the local session either way
        }
        clearCustomerSession();
        refreshNavLabel();
        modal.classList.remove('open');
    });

    refreshNavLabel();
});
