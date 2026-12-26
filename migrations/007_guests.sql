-- Guests (family and friends): a user with guest_of set sees that owner's plans and places,
-- read-only, but may add city pins (removing only their own) and write in the plans' chats.
-- messages.sender and plan_pins.added_by say which user wrote or added it (NULL: the owner,
-- or from before guests).
ALTER TABLE users ADD COLUMN guest_of VARCHAR(254);
ALTER TABLE messages ADD COLUMN sender VARCHAR(254);
ALTER TABLE plan_pins ADD COLUMN added_by VARCHAR(254);
