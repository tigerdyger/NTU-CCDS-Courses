function [D, details] = ssd_disparity(left, right, window_height, window_width)
%SSD_DISPARITY Same-scanline SSD; D(y,x_left) = x_left - x_right.
validateattributes(left, {'numeric', 'logical'}, {'2d', 'real', 'finite', 'nonempty'});
validateattributes(right, {'numeric', 'logical'}, {'2d', 'real', 'finite', 'nonempty'});
if ~isequal(size(left), size(right))
    error('ssd:ImageSize', 'Left and right grayscale images must have matching sizes.');
end
validateattributes(window_height, {'numeric'}, {'scalar', 'integer', 'positive', 'finite'});
validateattributes(window_width, {'numeric'}, {'scalar', 'integer', 'positive', 'finite'});
[height, width] = size(left);
if mod(window_height, 2) == 0 || mod(window_width, 2) == 0 || ...
        window_height > height || window_width > width
    error('ssd:WindowSize', 'Window dimensions must be odd and fit inside the images.');
end
L = im2double(left);
R = im2double(right);
if any(L(:) < 0 | L(:) > 1) || any(R(:) < 0 | R(:) > 1)
    error('ssd:ImageRange', 'Floating-point grayscale inputs must be in [0,1].');
end
radius_y = (window_height-1)/2;
radius_x = (window_width-1)/2;
rows = radius_y+1:height-radius_y;
cols = radius_x+1:width-radius_x;
best_cost = inf(numel(rows), numel(cols));
best_disparity = nan(size(best_cost));
num_minima = zeros(size(best_cost));
candidates = [0, reshape([1:14; -(1:14)], 1, [])];
kernel = ones(window_height, window_width);
for d = candidates
    overlap = max(1, 1+d):min(width, width+d);
    if numel(overlap) < window_width
        continue;
    end
    squared_difference = zeros(height, width);
    squared_difference(:, overlap) = (L(:, overlap)-R(:, overlap-d)).^2;
    cost = conv2(squared_difference, kernel, 'valid');
    valid_cols = cols-d >= radius_x+1 & cols-d <= width-radius_x;
    cost(:, ~valid_cols) = inf;
    better = cost < best_cost;
    tied = isfinite(cost) & cost == best_cost;
    num_minima(tied) = num_minima(tied)+1;
    num_minima(better) = 1;
    best_cost(better) = cost(better);
    best_disparity(better) = d;
end
D = nan(height, width);
D(rows, cols) = best_disparity;
details = struct('window', [window_height, window_width], ...
    'candidates', candidates, ...
    'tie_policy', 'Smallest absolute disparity; positive before negative for equal magnitude', ...
    'valid_mask', isfinite(D), ...
    'best_ssd', nan(height, width), 'num_minima', zeros(height, width));
details.best_ssd(rows, cols) = best_cost;
details.num_minima(rows, cols) = num_minima;
end
