-- Delhi Real Estate Database Migration SQL Script
-- =================================================
-- This script replaces US property data with Delhi, India data
-- while maintaining the same database schema and relationships.

-- Disable foreign key constraints during migration
PRAGMA foreign_keys = OFF;

-- Clear existing data (in dependency order)
DELETE FROM transactions;
DELETE FROM property_owners;
DELETE FROM owners;
DELETE FROM properties;

-- Reset auto-increment counters
DELETE FROM sqlite_sequence;

-- Insert Delhi Properties (20 properties)
INSERT INTO properties (property_code, address, property_type, bedrooms, bathrooms, square_feet, price, status, listing_date, description) VALUES
('P-123', 'A-45 Connaught Place, Central Delhi, Delhi 110001', 'Commercial Space', 0, 0, 1200, 12500000.00, 'Active', '2024-01-15', 'Prime commercial space in heart of Delhi, ideal for flagship stores'),
('P-124', 'B-234 Greater Kailash I, South Delhi, Delhi 110048', 'Apartment', 3, 2, 1800, 8500000.00, 'Sold', '2024-02-01', 'Luxury 3BHK apartment with modern amenities and park view'),
('P-125', 'C-789 Lajpat Nagar IV, South Delhi, Delhi 110024', 'Builder Floor', 4, 3, 2200, 6800000.00, 'Active', '2024-03-10', 'Spacious 4BHK builder floor with parking, near metro station'),
('P-126', 'D-567 Karol Bagh, Central Delhi, Delhi 110005', 'Apartment', 2, 2, 1100, 4500000.00, 'Pending', '2024-02-20', 'Well-connected 2BHK apartment near metro and market'),
('P-127', 'E-890 Dwarka Sector 12, South West Delhi, Delhi 110075', 'Villa', 5, 4, 3500, 15000000.00, 'Active', '2024-03-05', 'Independent villa with garden, modern amenities in planned sector'),
('P-128', 'F-123 Janakpuri, West Delhi, Delhi 110058', 'Apartment', 3, 2, 1400, 5200000.00, 'Active', '2024-01-20', '3BHK apartment in established residential area with good connectivity'),
('P-129', 'G-456 Rohini Sector 15, North West Delhi, Delhi 110089', 'Builder Floor', 3, 2, 1600, 4800000.00, 'Active', '2024-02-10', 'Modern builder floor with amenities, peaceful residential area'),
('P-130', 'H-789 Laxmi Nagar, East Delhi, Delhi 110092', 'Apartment', 2, 1, 900, 3200000.00, 'Sold', '2024-01-30', 'Affordable 2BHK apartment near metro, good for investment'),
('P-131', 'J-234 Vasant Kunj, South West Delhi, Delhi 110070', 'Villa', 4, 4, 2800, 18500000.00, 'Active', '2024-01-25', 'Luxury villa in upscale neighborhood with club facilities'),
('P-132', 'K-567 Defence Colony, South Delhi, Delhi 110024', 'Apartment', 3, 3, 2000, 11200000.00, 'Active', '2024-02-05', 'Premium 3BHK in prestigious Defence Colony with balconies'),
('P-133', 'L-890 Green Park, South Delhi, Delhi 110016', 'Builder Floor', 4, 3, 2100, 9500000.00, 'Pending', '2024-02-15', 'Elegant builder floor in Green Park, close to metro'),
('P-134', 'M-123 Hauz Khas, South Delhi, Delhi 110016', 'Apartment', 2, 2, 1300, 7800000.00, 'Active', '2024-03-01', 'Modern 2BHK in trendy Hauz Khas village area'),
('P-135', 'N-456 Pitampura, North West Delhi, Delhi 110034', 'Apartment', 3, 2, 1450, 5400000.00, 'Active', '2024-01-28', '3BHK apartment in developed Pitampura with good amenities'),
('P-136', 'O-789 Mayur Vihar Phase I, East Delhi, Delhi 110091', 'Builder Floor', 3, 2, 1350, 4900000.00, 'Sold', '2024-02-12', 'Well-maintained builder floor near Yamuna, good connectivity'),
('P-137', 'P-345 Tilak Nagar, West Delhi, Delhi 110018', 'Apartment', 2, 1, 1000, 3800000.00, 'Active', '2024-02-25', 'Affordable 2BHK in established Tilak Nagar area'),
('P-138', 'Q-678 Preet Vihar, East Delhi, Delhi 110092', 'Apartment', 3, 2, 1250, 4200000.00, 'Pending', '2024-03-08', '3BHK apartment in family-friendly Preet Vihar locality'),
('P-139', 'R-901 Shahdara, North East Delhi, Delhi 110032', 'Apartment', 2, 1, 850, 2800000.00, 'Active', '2024-02-18', 'Budget 2BHK apartment in Shahdara, good for first-time buyers'),
('P-140', 'S-234 Nangloi, West Delhi, Delhi 110041', 'Builder Floor', 2, 1, 950, 3100000.00, 'Active', '2024-03-02', 'Compact builder floor in emerging Nangloi area'),
('P-141', 'T-567 Nehru Place, South Delhi, Delhi 110019', 'Commercial Space', 0, 0, 800, 8500000.00, 'Active', '2024-01-18', 'Commercial office space in IT hub Nehru Place'),
('P-142', 'U-890 Rajouri Garden, West Delhi, Delhi 110027', 'Commercial Space', 0, 0, 600, 6200000.00, 'Sold', '2024-02-08', 'Retail shop in busy Rajouri Garden market');

-- Insert Delhi Property Owners (20 owners)
INSERT INTO owners (name, email, phone, address) VALUES
('Rajesh Kumar Sharma', 'rajesh.sharma@gmail.com', '+91-98100-12345', 'M-45 Greater Kailash II, Delhi'),
('Priya Singh', 'priya.singh@yahoo.com', '+91-98101-23456', 'A-67 Defence Colony, Delhi'),
('Amit Gupta', 'amit.gupta@hotmail.com', '+91-98102-34567', 'B-89 Lajpat Nagar III, Delhi'),
('Sunita Aggarwal', 'sunita.aggarwal@gmail.com', '+91-98103-45678', 'C-123 Karol Bagh, Delhi'),
('Vikram Malhotra', 'vikram.malhotra@outlook.com', '+91-98104-56789', 'D-234 Connaught Place, Delhi'),
('Neeta Joshi', 'neeta.joshi@gmail.com', '+91-98105-67890', 'E-345 Dwarka Sector 10, Delhi'),
('Ravi Agarwal', 'ravi.agarwal@rediffmail.com', '+91-98106-78901', 'F-456 Janakpuri, Delhi'),
('Meera Kapoor', 'meera.kapoor@gmail.com', '+91-98107-89012', 'G-567 Rohini Sector 18, Delhi'),
('Arjun Mehta', 'arjun.mehta@gmail.com', '+91-98108-90123', 'H-678 Vasant Kunj, Delhi'),
('Kavita Sharma', 'kavita.sharma@yahoo.com', '+91-98109-01234', 'I-789 Defence Colony, Delhi'),
('Rohit Verma', 'rohit.verma@hotmail.com', '+91-98110-12345', 'J-890 Green Park, Delhi'),
('Anjali Sinha', 'anjali.sinha@gmail.com', '+91-98111-23456', 'K-901 Hauz Khas, Delhi'),
('Deepak Jain', 'deepak.jain@outlook.com', '+91-98112-34567', 'L-012 Pitampura, Delhi'),
('Pooja Bansal', 'pooja.bansal@gmail.com', '+91-98113-45678', 'M-123 Mayur Vihar, Delhi'),
('Sanjay Kumar', 'sanjay.kumar@rediffmail.com', '+91-98114-56789', 'N-234 Tilak Nagar, Delhi'),
('Rashmi Gupta', 'rashmi.gupta@yahoo.com', '+91-98115-67890', 'O-345 Preet Vihar, Delhi'),
('Manish Agarwal', 'manish.agarwal@gmail.com', '+91-98116-78901', 'P-456 Shahdara, Delhi'),
('Nisha Malhotra', 'nisha.malhotra@hotmail.com', '+91-98117-89012', 'Q-567 Nangloi, Delhi'),
('Suresh Chand', 'suresh.chand@gmail.com', '+91-98118-90123', 'R-678 Nehru Place, Delhi'),
('Divya Agarwal', 'divya.agarwal@outlook.com', '+91-98119-01234', 'S-789 Rajouri Garden, Delhi');

-- Link Properties to Owners (20 properties)
INSERT INTO property_owners (property_id, owner_id, ownership_percentage, start_date, end_date) VALUES
(1, 5, 100.00, '2024-01-15', NULL),  -- P-123 owned by Vikram Malhotra
(2, 1, 100.00, '2023-08-01', '2024-02-01'),  -- P-124 was owned by Rajesh, now sold
(3, 3, 100.00, '2024-03-10', NULL),  -- P-125 owned by Amit Gupta
(4, 4, 100.00, '2024-02-20', NULL),  -- P-126 owned by Sunita Aggarwal
(5, 2, 100.00, '2024-03-05', NULL),  -- P-127 owned by Priya Singh
(6, 6, 100.00, '2024-01-20', NULL),  -- P-128 owned by Neeta Joshi
(7, 7, 100.00, '2024-02-10', NULL),  -- P-129 owned by Ravi Agarwal
(8, 8, 100.00, '2023-10-01', '2024-01-30'),  -- P-130 was owned by Meera, now sold
(9, 9, 100.00, '2024-01-25', NULL),   -- P-131 owned by Arjun Mehta
(10, 10, 100.00, '2024-02-05', NULL), -- P-132 owned by Kavita Sharma
(11, 11, 100.00, '2024-02-15', NULL), -- P-133 owned by Rohit Verma
(12, 12, 100.00, '2024-03-01', NULL), -- P-134 owned by Anjali Sinha
(13, 13, 100.00, '2024-01-28', NULL), -- P-135 owned by Deepak Jain
(14, 14, 100.00, '2023-12-01', '2024-02-12'), -- P-136 was owned by Pooja, now sold
(15, 15, 100.00, '2024-02-25', NULL), -- P-137 owned by Sanjay Kumar
(16, 16, 100.00, '2024-03-08', NULL), -- P-138 owned by Rashmi Gupta
(17, 17, 100.00, '2024-02-18', NULL), -- P-139 owned by Manish Agarwal
(18, 18, 100.00, '2024-03-02', NULL), -- P-140 owned by Nisha Malhotra
(19, 19, 100.00, '2024-01-18', NULL), -- P-141 owned by Suresh Chand
(20, 20, 100.00, '2023-11-01', '2024-02-08'); -- P-142 was owned by Divya, now sold

-- Insert Delhi Transactions (expanded)
INSERT INTO transactions (property_id, transaction_type, amount, transaction_date, buyer_id, seller_id, notes) VALUES
(2, 'Sale', 8500000.00, '2024-02-01', 1, 1, 'Completed sale to first-time buyer, premium location'),
(8, 'Sale', 3200000.00, '2024-01-30', 8, 8, 'Investment purchase, good rental potential'),
(4, 'Purchase', 4500000.00, '2024-02-20', 4, 7, 'Pending home loan approval, first home purchase'),
(5, 'Rent Inquiry', 85000.00, '2024-03-15', 6, 2, 'Monthly rental inquiry for villa, corporate lease'),
(14, 'Sale', 4900000.00, '2024-02-12', 14, 14, 'Quick sale to relocating family, good deal'),
(20, 'Sale', 6200000.00, '2024-02-08', 20, 20, 'Commercial property sold to expanding business'),
(11, 'Purchase', 9500000.00, '2024-02-15', 11, 15, 'Pending documentation, premium builder floor'),
(16, 'Purchase', 4200000.00, '2024-03-08', 16, 12, 'Pending society approval, family relocation'),
(9, 'Rent Inquiry', 125000.00, '2024-03-12', 9, 5, 'Luxury villa rental inquiry, diplomatic lease'),
(10, 'Investment Inquiry', 11200000.00, '2024-03-20', 10, 3, 'Investment inquiry for premium apartment');

-- Re-enable foreign key constraints
PRAGMA foreign_keys = ON;

-- Verification queries
.print "=== Delhi Migration Complete ==="
.print "Property Count:"
SELECT COUNT(*) as property_count FROM properties;

.print "Sample Properties:"
SELECT property_code, address, price FROM properties LIMIT 3;

.print "Sample Owners:"
SELECT name, phone FROM owners LIMIT 3;

.print "=== Migration Summary ==="
.print "✅ Database now contains Delhi real estate data"
.print "🏠 Properties: Commercial spaces, apartments, builder floors, villas"
.print "📍 Locations: Connaught Place, Greater Kailash, Lajpat Nagar, Karol Bagh, Dwarka"
.print "💰 Prices: ₹28L - ₹1.85Cr (realistic Delhi market prices)"
.print "👥 Owners: 20 Indian property owners with local contact details"